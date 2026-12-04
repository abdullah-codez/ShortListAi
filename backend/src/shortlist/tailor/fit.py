"""Fit the tailored document to the original's page count (M3-T9; docs/TAILORING_PIPELINE.md →
Fit). Format belongs to the user (invariant 5), so this never shrinks fonts or margins. In order:
compile; if over, one tighten pass over the AI-written bullets; if still over, hide the lowest-value
bullets (up to 6), each a change the user can reject; then finish and say how far it is over."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.models import ContentTree, DocumentVersion, EditOp, Node
from shortlist.llm.port import ModelPort, PromptRef, RunCtx
from shortlist.logs import get_logger
from shortlist.tailor import edits
from shortlist.tailor.types import ClaimItem, Fact, Requirement

log = get_logger(__name__)
TIGHTEN = PromptRef(name="tailor_tighten")
MAX_TIGHTEN = 8  # bullets offered to the tightener
MAX_HIDES = 6
PageCounter = Callable[[DocumentVersion], Awaitable[int]]  # raises on a compile failure


class Fitted(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    version: DocumentVersion
    applied: list[EditOp]
    pages: int | None  # None when it was never compiled
    target: int
    hidden: int = 0
    tightened: int = 0

    @property
    def over(self) -> int:
        return max(0, (self.pages or 0) - self.target)


def _build(
    start: DocumentVersion, ops: Sequence[EditOp], facts: Mapping[str, Fact], run_id: UUID
) -> tuple[DocumentVersion, list[EditOp]]:
    version, applied, _ = edits.apply_each(start, ops, facts, run_id)
    return version, applied


def hide_candidates(
    tree: ContentTree, items: Sequence[ClaimItem], facts: Mapping[str, Fact], keep: set[str]
) -> list[str]:
    """Bullet ids, lowest value first: bullets no met must-have rests on, in reverse document order
    (the oldest entries sit last), and never the last visible bullet of an entry."""
    protected = set(keep)
    for item in items:
        if item.state == "met":
            protected |= {facts[i].node_id or "" for i in item.fact_ids if i in facts}
    out: list[str] = []

    def visit(node: Node) -> None:
        if node.hidden:
            return
        bullets = [c for c in node.children if c.kind == "bullet" and not c.hidden]
        if node.kind == "entry" and len(bullets) > 1:
            out.extend(b.id for b in bullets[1:] if b.id not in protected)  # the first stays
        for child in node.children:
            visit(child)

    visit(tree.root)
    return list(reversed(out))


async def fit(
    port: ModelPort,
    start: DocumentVersion,
    ops: Sequence[EditOp],
    reqs: Sequence[Requirement],
    items: Sequence[ClaimItem],
    facts: Sequence[Fact],
    *,
    target: int | None,
    count: PageCounter | None,
    run_id: UUID,
    run: RunCtx,
) -> Fitted:
    by_id = {f.id: f for f in facts}
    version, applied = _build(start, ops, by_id, run_id)
    if count is None or target is None:
        return Fitted(version=version, applied=applied, pages=None, target=target or 0)
    pages = await _pages(count, version)
    if pages is None:  # the tailored version doesn't compile: drop its edits, keep the user's text
        log.warning("tailor.fit.compile_failed", run_id=str(run_id))
        version, applied = _build(start, [], by_id, run_id)
        return Fitted(
            version=version, applied=[], pages=await _pages(count, version), target=target
        )
    if pages <= target:
        return Fitted(version=version, applied=applied, pages=pages, target=target)
    # one tighten pass over what the AI wrote, longest first
    rewrites = [o for o in applied if o.op == "rewrite_bullet"]
    written = sorted(rewrites, key=lambda o: -len(o.text or ""))
    shorter = await _tighten(port, start.tree, written[:MAX_TIGHTEN], reqs, facts, run=run)
    tightened = len(shorter)
    if shorter:
        new_ops = [shorter.get(o.op_id, o) for o in ops]
        again, again_applied = _build(start, new_ops, by_id, run_id)
        pages_again = await _pages(count, again)
        if pages_again is not None:
            version, applied, pages = again, again_applied, pages_again
    if pages <= target:
        return Fitted(version=version, applied=applied, pages=pages, target=target,
                      tightened=tightened)  # fmt: skip
    # hide the lowest-value bullets, up to six, then compile once
    touched = {o.node_id for o in applied if o.node_id}
    victims = hide_candidates(version.tree, items, by_id, touched)[:MAX_HIDES]
    hides = [
        EditOp(
            op_id=f"hide_{n}", op="hide", node_id=node_id, reason="Hidden to keep the page limit."
        )
        for n, node_id in enumerate(victims, 1)
    ]
    hidden_version, hidden_applied = _build(start, [*applied, *hides], by_id, run_id)
    hidden = len(hidden_applied) - len(applied)
    after = await _pages(count, hidden_version)
    if hidden and after is not None:
        version, applied, pages = hidden_version, hidden_applied, after
    else:
        hidden = 0
    log.info("tailor.fit", run_id=str(run_id), pages=pages, target=target, hidden=hidden,
             tightened=tightened)  # fmt: skip
    return Fitted(version=version, applied=applied, pages=pages, target=target, hidden=hidden,
                  tightened=tightened)  # fmt: skip


async def _pages(count: PageCounter, version: DocumentVersion) -> int | None:
    try:
        return await count(version)
    except Exception as exc:  # noqa: BLE001 - a compile failure is an outcome here, not a crash
        log.warning("tailor.fit.compile_error", error=type(exc).__name__)
        return None


async def _tighten(
    port: ModelPort,
    tree: ContentTree,
    written: Sequence[EditOp],
    reqs: Sequence[Requirement],
    facts: Sequence[Fact],
    *,
    run: RunCtx,
) -> dict[str, EditOp]:
    """Shorter versions (vetted like any edit) of the AI-written ops, by the op they replace."""
    if not written:
        return {}
    by_id = {f.id: f for f in facts}
    lines = "\n".join(f"[{o.node_id}] {o.text}" for o in written)
    out = await port.structured(
        "write", TIGHTEN,
        {"bullets": lines, "facts": edits.render_facts_for_writer(facts)},
        edits.EditsOutput, run=run,
    )  # fmt: skip
    replaced: dict[str, EditOp] = {}
    for new in out.ops:
        old = next((o for o in written if o.node_id == new.node_id), None)
        if old is None or new.op != "rewrite_bullet" or len(new.text or "") >= len(old.text or ""):
            continue
        # the shorter text keeps the old op's identity and is vetted against the *original* wording
        candidate = old.model_copy(update={"text": new.text, "cites": new.cites})
        kept, _ = edits.vet([candidate], tree, by_id, reqs)
        if kept and not await edits.unsupported(port, kept, by_id, tree, run=run):
            replaced[old.op_id] = kept[0]
    return replaced

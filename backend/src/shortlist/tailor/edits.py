"""The write stage (M3-T7, T8; docs/TAILORING_PIPELINE.md → Edits and Verification).

The model proposes edit ops; code decides which stand. An op survives only if it is an allowed
kind, cites known facts, passes the deterministic checks (`checks.py`), is judged supported by one
`verify_support` call, and applies cleanly through `docmodel`. Anything else is dropped and the
user's own text stays (REVISED.md §6, invariant 6). Tailoring never deletes, never touches a locked
field, and never writes LaTeX: the op schema has no way to.
"""

import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from shortlist.docmodel.apply import apply_edit_ops
from shortlist.docmodel.models import ContentTree, DocumentVersion, EditOp, Node
from shortlist.docmodel.text import node_text
from shortlist.docmodel.tree import walk
from shortlist.docmodel.validate import InvalidOp
from shortlist.llm.port import ModelPort, PromptRef, RunCtx
from shortlist.logs import get_logger
from shortlist.rules import canon
from shortlist.tailor import checks
from shortlist.tailor.claim_map import skill_shown
from shortlist.tailor.jd import in_text
from shortlist.tailor.mirror import merge as mirror_merge
from shortlist.tailor.mirror import mirror_ops
from shortlist.tailor.types import ClaimItem, Fact, Requirement

log = get_logger(__name__)
EDITS = PromptRef(name="tailor_edits")
SUPPORT = PromptRef(name="verify_support")
ALLOWED_OPS = frozenset({"rewrite_bullet", "add_bullet", "rewrite_skills_row", "move"})
TEXT_OPS = frozenset({"rewrite_bullet", "add_bullet"})
MAX_OPS = 30
MAX_TARGETS = 8  # bullets the writer is asked to bring a term into (D-87)
RULES = (
    "One sentence per bullet, starting with a strong past-tense verb (present tense in a current "
    "role). No first person. Numbers as digits. No placeholders. Keep it under 300 characters."
)


class EditsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ops: list[EditOp] = Field(default_factory=list, max_length=MAX_OPS)


class SupportResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op_id: str
    supported: bool


class SupportOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[SupportResult] = Field(default_factory=list)


Dropped = Literal[
    "not_allowed", "unknown_fact", "no_cite", "number", "skill", "drift", "rules", "unsupported",
    "invalid", "no_change", "removes_item", "unanchored",
]  # fmt: skip


class Edited(BaseModel):
    """What the write stage produced: the new version, the ops that stood, and why others fell."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    start: DocumentVersion  # version 0: the base as it was
    kept: list[EditOp]  # the ops that passed vetting and verification, before applying
    version: DocumentVersion  # version 1 (or 0 when nothing stood)
    applied: list[EditOp]
    dropped: dict[str, int]


# ---------------------------------------------------------------------------- what the model sees


def render_document(tree: ContentTree) -> str:
    """The visible nodes as `[id] kind: text`, entries as their title and company."""
    lines: list[str] = []

    def visit(node: Node) -> None:
        if node.hidden:
            return
        if node.kind == "entry":
            head = " at ".join(x for x in (node.fields.get("title"), node.fields.get("org")) if x)
            lines.append(f"[{node.id}] entry: {head or node.fields.get('subtitle', '')}")
        elif node.kind in ("bullet", "skills_row", "paragraph"):
            text = node_text(node)
            if text:
                lines.append(f"[{node.id}] {node.kind}: {text}")
        for child in node.children:
            visit(child)

    for top in tree.root.children:
        visit(top)
    return "\n".join(lines)


def render_claims(
    reqs: Sequence[Requirement], items: Sequence[ClaimItem], facts: Mapping[str, Fact]
) -> str:
    """Only what the candidate meets, each with the facts that show it."""
    by_id = {r.id: r for r in reqs}
    lines = [
        f"- {by_id[i.requirement_id].text} (facts: {', '.join(i.fact_ids)})"
        for i in items
        if i.state == "met" and i.requirement_id in by_id and all(f in facts for f in i.fact_ids)
    ]
    return "\n".join(lines) or "(none: make only edits that improve clarity from the facts)"


def render_targets(
    tree: ContentTree, reqs: Sequence[Requirement], items: Sequence[ClaimItem],
    facts: Mapping[str, Fact],
) -> str:  # fmt: skip
    """The posting's exact terms for met requirements that no visible bullet uses yet, each with
    the bullet whose own facts show it (D-87): where a keyword reads best, in context."""
    bullets = _visible_bullets(tree.root)
    by_id = {r.id: r for r in reqs}
    used = "\n".join(bullets.values())
    lines: list[str] = []
    for item in items:
        req = by_id.get(item.requirement_id)
        if item.state != "met" or req is None or not req.terms:
            continue
        if any(in_text(t, used) for t in req.terms):
            continue
        cited = [facts[f] for f in item.fact_ids if f in facts]
        for term in req.terms:
            home = next((f for f in cited if f.source == "resume" and f.node_id in bullets
                         and skill_shown(term, f)), None)  # fmt: skip
            if home is None or home.node_id is None:
                continue
            other = canon.other_form(term)
            both = (f' (the bullet says "{other}": write "{_pair(term, other)}")'
                    if other and in_text(other, bullets[home.node_id]) else "")  # fmt: skip
            lines.append(f'- "{term}" in [{home.node_id}] (facts: {home.id}){both}')
            break
    return "\n".join(lines[:MAX_TARGETS]) or "(none)"


def _visible_bullets(node: Node) -> dict[str, str]:
    if node.hidden:
        return {}
    out = {node.id: node_text(node)} if node.kind == "bullet" else {}
    for child in node.children:
        out.update(_visible_bullets(child))
    return out


def _pair(term: str, other: str) -> str:
    """Long form first, abbreviation in brackets: "machine learning (ML)"."""
    long, short = (term, other) if len(term) > len(other) else (other, term)
    return f"{long} ({short})"


def render_facts_for_writer(facts: Sequence[Fact]) -> str:
    return "\n".join(
        f"[{f.id}] ({f.node_id or 'context'}) {f.text}" + (f" [{f.period}]" if f.period else "")
        for f in facts
    )


async def propose(
    port: ModelPort,
    tree: ContentTree,
    reqs: Sequence[Requirement],
    items: Sequence[ClaimItem],
    facts: Sequence[Fact],
    *,
    run: RunCtx,
) -> list[EditOp]:
    by_id = {f.id: f for f in facts}
    out = await port.structured(
        "write", EDITS,
        {"document": render_document(tree), "claims": render_claims(reqs, items, by_id),
         "targets": render_targets(tree, reqs, items, by_id),
         "facts": render_facts_for_writer(facts), "rules": RULES},
        EditsOutput, run=run,
    )  # fmt: skip
    return out.ops


# ---------------------------------------------------------------------------- deterministic vetting


def _node(tree: ContentTree, node_id: str | None) -> Node | None:
    return next((n for n in walk(tree.root) if n.id == node_id), None) if node_id else None


def vet(
    ops: Sequence[EditOp],
    tree: ContentTree,
    facts: Mapping[str, Fact],
    reqs: Sequence[Requirement],
) -> tuple[list[EditOp], list[tuple[str, Dropped]]]:
    """Keep the ops that pass every deterministic check; say why the others fell."""
    vocab = checks.vocabulary(facts, [s for r in reqs for s in r.skills])
    kept: list[EditOp] = []
    dropped: list[tuple[str, Dropped]] = []
    seen: set[str] = set()
    for proposed in ops:
        op = _tidy_row(proposed, tree)
        reason = _vet_one(op, tree, facts, vocab)
        if op.op_id in seen:
            reason = "invalid"  # a repeated op id can't be told apart in the change list
        seen.add(op.op_id)
        if reason is None:
            kept.append(op)
        else:
            dropped.append((op.op_id, reason))
    return kept, dropped


def _vet_one(
    op: EditOp, tree: ContentTree, facts: Mapping[str, Fact], vocab: Sequence[str]
) -> Dropped | None:
    if op.op not in ALLOWED_OPS:
        return "not_allowed"
    if op.op == "move":
        return None  # no text; docmodel checks the structure
    cited_ids = [i for ids in op.cites.values() for i in ids]
    if any(i not in facts for i in cited_ids):
        return "unknown_fact"
    target = _node(tree, op.node_id)
    if op.op == "rewrite_skills_row":
        return _vet_skills_row(op, target, facts)
    cited = [facts[i] for i in op.cites.get("text", [])]
    if not cited:
        return "no_cite"
    text = op.text or ""
    origin = node_text(target) if target is not None and op.op == "rewrite_bullet" else ""
    if origin and _bare(text) == _bare(origin):  # only a full stop or spacing differs
        return "no_change"
    parent = op.parent_id if op.op == "add_bullet" else op.node_id
    entry = checks.entry_of(tree, parent) if parent else None
    entry_id = entry.id if entry is not None else (parent if parent else None)
    if any(f.source == "answer" and f.kind == "skill_use" and f.node_id is None for f in cited):
        return "unanchored"  # a side-project yes belongs in the skills row, never under a job
    if any(
        f.source == "answer" and f.node_id is not None
        and (op.op != "rewrite_bullet" or op.node_id != f.node_id)
        for f in cited
    ):  # fmt: skip
        return "unanchored"  # an answer about one bullet (its number, its owner) stays on it
    if not any(_in_entry(tree, f, entry) for f in cited):
        return "unanchored"  # context and card facts may add to, never replace, this entry's own
    if checks.number_problem(text, cited, origin):
        return "number"
    if checks.skill_problem(text, cited, vocab, origin):
        return "skill"
    if checks.drift_problem(text, cited, tree, entry_id, origin):
        return "drift"
    if checks.writing_problem(text):
        return "rules"
    return None


def _bare(text: str) -> str:
    return " ".join(text.split()).rstrip(".").lower()


def _in_entry(tree: ContentTree, fact: Fact, entry: Node | None) -> bool:
    """Whether the fact quotes a node inside the same entry (or, for no entry, the same level)."""
    if fact.node_id is None:
        return False
    found = checks.entry_of(tree, fact.node_id)
    return (found.id if found else None) == (entry.id if entry else None)


def _tidy_row(op: EditOp, tree: ContentTree) -> EditOp:
    """A skills row keeps every item it had (a reorder or an addition is the only change), and
    cites only the items it adds. This repairs form, never content: the added items are still
    checked against their cited facts."""
    target = _node(tree, op.node_id)
    if op.op != "rewrite_skills_row" or target is None or op.items is None:
        return op
    items: list[str] = []
    for item in [*(i.strip() for i in op.items), *target.items]:
        if item and item.lower() not in {i.lower() for i in items}:
            items.append(item)
    old = {i.lower() for i in target.items}
    cites = {k: v for k, v in op.cites.items() if k.lower() not in old and k in items}
    return op.model_copy(update={"items": items, "cites": cites})


def _vet_skills_row(op: EditOp, target: Node | None, facts: Mapping[str, Fact]) -> Dropped | None:
    if target is None or op.items is None:
        return "invalid"
    old = {i.strip().lower() for i in target.items}
    new = [i.strip() for i in op.items]
    if not old <= {i.lower() for i in new}:
        return "removes_item"  # tailoring never deletes
    added = [i for i in new if i.lower() not in old]
    if not added:
        return (
            "no_change" if [i.lower() for i in new] == [i.lower() for i in target.items] else None
        )
    for item in added:
        cited = [facts[i] for i in op.cites.get(item, [])]
        if not cited:
            return "no_cite"
        if not any(skill_shown(item, f) for f in cited):
            return "skill"
    return None


# ---------------------------------------------------------------------------- support check (T8)


def render_for_support(ops: Sequence[EditOp], facts: Mapping[str, Fact], tree: ContentTree) -> str:
    blocks = []
    for op in ops:
        parent = op.parent_id if op.op == "add_bullet" else op.node_id
        entry = checks.entry_of(tree, parent)
        where = (
            " at ".join(x for x in (entry.fields.get("title"), entry.fields.get("org")) if x)
            if entry is not None
            else "(no job)"
        )
        lines = [f"[{op.op_id}] under: {where}", f"  new text: {op.text}"]
        for i in dict.fromkeys(op.cites.get("text", [])):
            f = facts[i]
            place = "in this entry" if _in_entry(tree, f, entry) else "elsewhere"
            lines.append(f"  fact ({f.source}, {place}): {f.text}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


async def unsupported(
    port: ModelPort, ops: Sequence[EditOp], facts: Mapping[str, Fact], tree: ContentTree, *,
    run: RunCtx,
) -> set[str]:  # fmt: skip
    """Op ids the verifier says say more than their cited facts. Text ops only; a model that
    doesn't answer for an op leaves it unsupported (strict)."""
    texted = [op for op in ops if op.op in TEXT_OPS]
    if not texted:
        return set()
    out = await port.structured(
        "verify", SUPPORT, {"ops": render_for_support(texted, facts, tree)}, SupportOutput, run=run
    )
    ok = {r.op_id for r in out.results if r.supported}
    return {op.op_id for op in texted if op.op_id not in ok}


# ---------------------------------------------------------------------------- apply


def start_document(base: DocumentVersion, run_id: UUID) -> DocumentVersion:
    """Version 0 of a tailored document: a copy of the base under a new id, nothing changed."""
    return DocumentVersion.model_validate(
        {**base.model_dump(mode="json"), "document_id": str(uuid.uuid4()), "kind": "tailored",
         "version": 0, "parent_version": None, "created_by": "tailor", "run_id": str(run_id),
         "changes": []}
    )  # fmt: skip


def apply_each(
    start: DocumentVersion, ops: Sequence[EditOp], facts: Mapping[str, Fact], run_id: UUID
) -> tuple[DocumentVersion, list[EditOp], list[tuple[str, Dropped]]]:
    """Apply the ops one at a time; one the document model refuses is dropped, not the batch. The
    result is version 1 with every applied change pending (the user accepts or rejects each)."""
    node_of: dict[str, str | None] = {i: f.node_id for i, f in facts.items()}
    version = start
    applied: list[EditOp] = []
    dropped: list[tuple[str, Dropped]] = []
    for op in ops:
        try:
            version = apply_edit_ops(version, [op], facts=node_of, run_id=run_id)
        except InvalidOp:
            dropped.append((op.op_id, "invalid"))
            continue
        applied.append(op)
    final = DocumentVersion.model_validate(
        {**version.model_dump(mode="json"), "version": 1 if applied else 0,
         "parent_version": 0 if applied else None}
    )  # fmt: skip
    return final, applied, dropped


def with_job_wording(
    start: DocumentVersion, kept: Sequence[EditOp], reqs: Sequence[Requirement],
    items: Sequence[ClaimItem], facts: Mapping[str, Fact], run_id: UUID,
) -> list[EditOp]:  # fmt: skip
    """`kept` plus the job's wording for met requirements (mirror.py, D-86). The additions are
    vetted like the model's ops; when a merged op fails, the model's own op stands unchanged."""
    edited, _, _ = apply_each(start, kept, facts, run_id)
    additions = mirror_ops(edited.tree, reqs, items, facts)
    if not additions:
        return list(kept)
    merged = mirror_merge(kept, additions, start.tree)
    passed, _ = vet(merged, start.tree, facts, reqs)
    ok = {op.op_id for op in passed}
    by_id = {op.op_id: op for op in kept}
    out = [
        op if op.op_id in ok else by_id[op.op_id]
        for op in merged
        if op.op_id in ok or op.op_id in by_id
    ]
    log.info("tailor.job_wording", run_id=str(run_id),
             terms=sum(len(t) for t in additions.values()),
             refused=sum(op.op_id not in ok for op in merged))  # fmt: skip
    return out


async def tailor_edits(
    port: ModelPort,
    base: DocumentVersion,
    reqs: Sequence[Requirement],
    items: Sequence[ClaimItem],
    facts: Sequence[Fact],
    *,
    run_id: UUID,
    run: RunCtx,
    headline: EditOp | None = None,
) -> Edited:
    """Propose, vet, verify and apply. Returns the tailored version (unchanged if nothing stood).
    `headline` is the role check's headline change (role.py, D-87), applied like the others."""
    by_id = {f.id: f for f in facts}
    proposed = await propose(port, base.tree, reqs, items, facts, run=run)
    kept, dropped = vet(proposed, base.tree, by_id, reqs)
    weak = await unsupported(port, kept, by_id, base.tree, run=run)
    dropped += [(op_id, "unsupported") for op_id in sorted(weak)]
    kept = [op for op in kept if op.op_id not in weak]
    start = start_document(base, run_id)
    kept = with_job_wording(start, kept, reqs, items, by_id, run_id)
    if headline is not None:
        taken = {op.op_id for op in kept}
        n = 1
        while f"hl{n}" in taken:  # never shadow a writer op's id
            n += 1
        kept = [*kept, headline.model_copy(update={"op_id": f"hl{n}"})]
    version, applied, refused = apply_each(start, kept, by_id, run_id)
    dropped += refused
    counts = Counter(reason for _, reason in dropped)
    log.info("tailor.edits", run_id=str(run_id), proposed=len(proposed), applied=len(applied),
             dropped=dict(counts))  # fmt: skip
    return Edited(start=start, kept=kept, version=version, applied=applied, dropped=dict(counts))

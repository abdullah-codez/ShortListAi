"""Role match (D-87): is this resume for the posting's job, and may its headline take the posting's
title?

ATSs and recruiters weigh a title match heavily, so when the resume's headline (the title line
under the name, never a job title inside an entry) names the same job in other words ("GenAI
Developer" for "AI Engineer"), tailoring proposes the posting's exact title as a pending change.
When the resume is for another field entirely, the run stops with `role_mismatch` instead of
pretending a tailored resume will help.

A model judges the relation; code decides what happens, and only on agreement with the claim map:
- rename: relation `same`, the posting's title occurs in the posting verbatim, the headline is a
  short title line, and at least half the must-haves are met by cited facts;
- mismatch: relation `different` AND fewer than a third of the must-haves met;
- otherwise nothing changes.
"""

import re
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shortlist.docmodel.models import ContentTree, EditOp, Node
from shortlist.docmodel.text import node_text
from shortlist.docmodel.tree import walk
from shortlist.llm.port import ModelPort, PromptRef, RunCtx
from shortlist.tailor.jd import in_text
from shortlist.tailor.types import ClaimItem, Fact, Requirement

PROMPT = PromptRef(name="role_match")
Relation = Literal["same", "related", "different"]
Action = Literal["rename", "keep", "mismatch"]
MAX_TITLE_WORDS = 6
RENAME_AT = 0.5  # share of must-haves met before the headline may take the posting's title
MISMATCH_BELOW = 1 / 3  # share of must-haves met under which a `different` role stops the run
NOT_A_TITLE = re.compile(r"[|,;•·/@]|https?:|\d{3}")  # a tagline, list, link or number
# A level or a qualifier in the posting's title is a claim of its own: the headline takes the
# title only when the person's own titles already carry that level (never "Senior" from nowhere).
SENIORITY = re.compile(
    r"\b(senior|sr\.?|junior|jr\.?|lead|staff|principal|head|chief|director|manager|vp|"
    r"vice president|architect|distinguished|intern|ii|iii|iv)\b",
    re.IGNORECASE,
)
QUALIFIER = re.compile("[()\\-\u2013\u2014,/|:]")  # brackets, dashes, commas, slashes
OP_ID = "hl1"


class RoleMatchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    posting_title: str = Field(max_length=80)
    headline_id: str | None = None
    relation: Relation
    reason: str = Field(max_length=300)


class RoleDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    action: Action
    relation: Relation
    posting_title: str | None  # None when the model's title isn't in the posting
    headline_id: str | None
    headline: str | None  # the headline's text as it was
    must_met: int
    must_total: int


def headline_lines(tree: ContentTree) -> list[Node]:
    """The header's text lines: the only nodes that can be a headline."""
    header = next((n for n in tree.root.children if n.kind == "header"), None)
    if header is None:
        return []
    return [c for c in header.children if c.kind == "contact" and c.fields.get("type") == "text"]


def render_resume(tree: ContentTree) -> str:
    lines = [f"[{n.id}] header line: {n.fields.get('text', '')}" for n in headline_lines(tree)]
    for node in walk(tree.root):
        if node.hidden:
            continue
        if node.kind == "entry" and node.fields.get("title"):
            org = node.fields.get("org", "")
            lines.append(f"entry: {node.fields['title']}" + (f" at {org}" if org else ""))
        elif node.kind == "skills_row":
            lines.append(f"skills: {node_text(node)}")
    return "\n".join(lines)


async def role_match(
    port: ModelPort, jd: str, tree: ContentTree, *, run: RunCtx
) -> RoleMatchOutput:
    return await port.structured(
        "plan", PROMPT, {"posting": jd, "resume": render_resume(tree)}, RoleMatchOutput, run=run
    )


def _must(reqs: Sequence[Requirement], items: Sequence[ClaimItem]) -> tuple[int, int]:
    state = {i.requirement_id: i.state for i in items}
    must = [r for r in reqs if r.priority == "must"] or list(reqs)
    return sum(state.get(r.id) == "met" for r in must), len(must)


def decide(
    out: RoleMatchOutput, jd: str, tree: ContentTree, reqs: Sequence[Requirement],
    items: Sequence[ClaimItem],
) -> RoleDecision:  # fmt: skip
    title = _as_posted(" ".join(out.posting_title.split()), jd)
    ok_title = title is not None and 0 < len(title.split()) <= MAX_TITLE_WORDS
    title = title or ""
    lines = {n.id: n for n in headline_lines(tree)}
    node = lines.get(out.headline_id or "")
    text = node.fields.get("text", "") if node is not None else None
    short = (
        text is not None
        and 0 < len(text.split()) <= MAX_TITLE_WORDS
        and not NOT_A_TITLE.search(text)
    )
    met, total = _must(reqs, items)
    share = met / total if total else 0.0
    action: Action = "keep"
    if out.relation == "different" and share < MISMATCH_BELOW:
        action = "mismatch"
    elif (
        out.relation == "same" and ok_title and short and share >= RENAME_AT
        and (text or "").strip().lower() != title.lower()
        and not QUALIFIER.search(title) and _levels_backed(title, text or "", tree)
    ):  # fmt: skip
        action = "rename"
    return RoleDecision(
        action=action, relation=out.relation, posting_title=title if ok_title else None,
        headline_id=node.id if node is not None else None, headline=text, must_met=met,
        must_total=total,
    )  # fmt: skip


def _as_posted(title: str, jd: str) -> str | None:
    """The title as the posting writes it (its case), or None when the posting doesn't."""
    if not title:
        return None
    m = re.search(r"(?<![\w+#])" + re.escape(title) + r"(?![\w+#])", jd, re.IGNORECASE)
    return m.group(0) if m else None


def _levels_backed(title: str, headline: str, tree: ContentTree) -> bool:
    """Every level word in the posting's title (Senior, Lead...) is already in the person's
    headline or one of their entry titles."""
    own = " ".join([headline] + [n.fields.get("title", "") for n in walk(tree.root)
                                 if n.kind == "entry" and not n.hidden])  # fmt: skip
    return all(in_text(m.group(0), own) for m in SENIORITY.finditer(title))


def headline_op(
    decision: RoleDecision, items: Sequence[ClaimItem], reqs: Sequence[Requirement],
    facts: Mapping[str, Fact], op_id: str = OP_ID,
) -> EditOp | None:  # fmt: skip
    """The headline change for a `rename`, citing the resume facts behind the met must-haves."""
    if decision.action != "rename" or decision.headline_id is None or not decision.posting_title:
        return None
    must = {r.id for r in reqs if r.priority == "must"}
    cites = [
        f for i in items if i.state == "met" and i.requirement_id in must for f in i.fact_ids
        if f in facts and facts[f].source == "resume"
    ]  # fmt: skip
    if not cites:
        return None
    reason = f"The posting's own title, for the same job ({decision.headline} → it)"
    return EditOp(
        op_id=op_id, op="rewrite_headline", node_id=decision.headline_id,
        text=decision.posting_title, cites={"text": list(dict.fromkeys(cites))[:3]},
        reason=reason[:140],
    )  # fmt: skip


MISMATCH_MESSAGE = (
    "This resume is for a different kind of role than this job, so tailoring it wouldn't help. "
    "Upload a resume for this field, or tailor this one to a job closer to it."
)

"""Keyword mirroring (D-86): put the job's own wording on the page for what the person has shown.

An ATS keyword search is literal (Greenhouse's full-text search matches the exact term), so a
requirement the person meets but describes in other words ("ChromaDB" for "vector databases",
a skill confirmed on a card) still reads as missing. For every `met` requirement whose JD terms
aren't on the page, code picks the posting's term that a cited fact shows (`claim_map.skill_shown`:
the same skill or a listed specific -> general equivalent, never the reverse) and adds it to the
best-fitting skills row as a `rewrite_skills_row` op citing those facts. The op then goes through
`edits.vet` like any other, and lands as a pending change the user can reject.

Never: a new section or row (the format is the user's), a term the cited facts don't show, a
sentence in a skills row, or a requirement that only reached `confirm` or `gap`.
"""

from collections.abc import Mapping, Sequence

from shortlist.docmodel.models import ContentTree, EditOp, Node
from shortlist.docmodel.text import tree_text
from shortlist.docmodel.tree import walk
from shortlist.rules import canon
from shortlist.tailor.ats import AtsScore, ats_score, combine, keyword_hits
from shortlist.tailor.claim_map import PROFESSIONAL, skill_shown
from shortlist.tailor.jd import in_text
from shortlist.tailor.types import Card, ClaimItem, Fact, Requirement

MAX_TERM_WORDS = 4
MAX_TERM_CHARS = 40
OP_PREFIX = "kw"


def _generals() -> frozenset[str]:
    return frozenset(g for generals in canon.EQUIVALENTS.values() for g in generals)


def _is_skill_term(term: str, req: Requirement) -> bool:
    """A short skill name, not a phrase: one of the requirement's canonical skills, or a general
    term the equivalence table knows."""
    if len(term) > MAX_TERM_CHARS or len(term.split()) > MAX_TERM_WORDS:
        return False
    names = {s.lower() for s in canon.canonical_skills(term)}
    return (
        bool(names & {s.lower() for s in req.skills})
        or term.lower() in _generals()
        or canon.other_form(term) is not None
    )


def _visible_rows(tree: ContentTree) -> list[Node]:
    hidden: set[str] = set()
    rows: list[Node] = []
    for node in walk(tree.root):
        if node.hidden or node.id in hidden:
            hidden.update(c.id for c in node.children)
            continue
        if node.kind == "skills_row":
            rows.append(node)
    return rows


def _best_row(term: str, cited: Sequence[Fact], rows: Sequence[Node]) -> Node | None:
    """The row that already lists the skill the term generalises (Pinecone's row for "vector
    databases"), else the row holding the most of the cited facts' skills, else the first."""
    if not rows:
        return None
    shown = {s.lower() for f in cited for s in f.skills}

    def score(row: Node) -> tuple[int, int]:
        items = [i.lower() for i in row.items]
        related = sum(canon.equivalent(term, i) for i in items)
        return related, sum(i in shown for i in items)

    best = max(rows, key=score)
    return best if score(best) > (0, 0) else rows[0]


def mirror_ops(
    tree: ContentTree,
    reqs: Sequence[Requirement],
    items: Sequence[ClaimItem],
    facts: Mapping[str, Fact],
) -> dict[str, list[tuple[str, list[str], str]]]:
    """Per skills row id: the terms to add, each with the fact ids that show it and the
    requirement's text (for the change's reason). `tree` is the document as the other edits leave
    it, so a term an edit already brought in isn't added twice."""
    text = tree_text(tree, include_hidden=False)
    rows = _visible_rows(tree)
    state = {i.requirement_id: i for i in items}
    out: dict[str, list[tuple[str, list[str], str]]] = {}
    added: set[str] = set()
    for req in reqs:
        item = state.get(req.id)
        if item is None or item.state != "met" or not req.terms:
            continue
        if any(in_text(t, text) for t in req.terms):
            continue  # the posting's wording is already on the page
        cited = [facts[i] for i in item.fact_ids if i in facts]
        for term in req.terms:
            if term.lower() in added or not _is_skill_term(term, req):
                continue
            backing = [f for f in cited if skill_shown(term, f)]
            if not backing:
                continue
            row = _best_row(term, backing, rows)
            if row is None:
                break
            out.setdefault(row.id, []).append((term, [f.id for f in backing], req.text))
            added.add(term.lower())
            text += "\n" + term
            break
    return out


def merge(
    kept: Sequence[EditOp],
    additions: Mapping[str, list[tuple[str, list[str], str]]],
    tree: ContentTree,
) -> list[EditOp]:
    """`kept` with the additions folded in: into the model's own op on that row when there is one
    (two pending changes on one row couldn't be accepted apart), else a new op per row. `tree` is
    the base the ops apply to."""
    rows = {n.id: n for n in walk(tree.root) if n.kind == "skills_row"}
    out: list[EditOp] = []
    done: set[str] = set()
    for op in kept:
        terms = additions.get(op.node_id or "") if op.op == "rewrite_skills_row" else None
        if terms and op.items is not None:
            out.append(_extended(op, op.items, terms))
            done.add(op.node_id or "")
        else:
            out.append(op)
    taken = {op.op_id for op in kept}
    n = 0
    for row_id, terms in sorted(additions.items()):
        if row_id in done or row_id not in rows:
            continue
        n += 1
        while f"{OP_PREFIX}{n}" in taken:  # never shadow a writer op's id
            n += 1
        base = EditOp(op_id=f"{OP_PREFIX}{n}", op="rewrite_skills_row", node_id=row_id,
                      items=list(rows[row_id].items), cites={}, reason="")  # fmt: skip
        out.append(_extended(base, rows[row_id].items, terms))
    return out


def _extended(
    op: EditOp, items: Sequence[str], terms: Sequence[tuple[str, list[str], str]]
) -> EditOp:
    have = {i.lower() for i in items}
    new = [t for t, _, _ in terms if t.lower() not in have]
    cites = {**op.cites, **{t: ids for t, ids, _ in terms if t in new}}
    reason = op.reason or ("Uses the job's wording: " + ", ".join(new))[:140]
    return op.model_copy(update={"items": [*items, *new], "cites": cites, "reason": reason})


# ---------------------------------------------------------------------------- what a yes is worth


def card_term(req: Requirement) -> str | None:
    """The posting's term a yes to this requirement's skill card puts on the page (through
    `mirror_ops`), or None when a yes can't: the requirement wants years or professional use (a
    side-project yes doesn't show those), or no term is a short name the skill stands for."""
    # one card asks one skill and `apply_answers` needs every skill said yes, so only a
    # single-skill requirement turns met on that yes
    if len(req.skills) != 1 or req.years is not None or PROFESSIONAL.search(req.text):
        return None
    skill = req.skills[0]
    for term in req.terms:
        if _is_skill_term(term, req) and canon.equivalent(term, skill):
            return term
    return None


def with_gains(
    cards: Sequence[Card], reqs: Sequence[Requirement], tree: ContentTree, title: str | None = None
) -> list[Card]:
    """Skill cards whose yes would add the posting's term say so, with the ATS match points it adds
    (the same score as the meter, D-85). The others are unchanged."""
    by_id = {r.id: r for r in reqs}
    now = ats_score(tree, reqs, title)
    out: list[Card] = []
    for card in cards:
        req = by_id.get(card.requirement_id or "")
        term = card_term(req) if req is not None and card.type == "yes_no" else None
        gain = _gain(tree, reqs, term, now) if term else 0
        if term and gain > 0:
            why = f"A yes adds \u201c{term}\u201d to your resume: ATS match +{gain}."
            if len(why) <= 100:
                card = card.model_copy(update={"why": why})
        out.append(card)
    return out


def _gain(tree: ContentTree, reqs: Sequence[Requirement], term: str, now: AtsScore) -> int:
    """Points the total gains once `term` is on the page (the parse part doesn't move)."""
    if not _visible_rows(tree):
        return 0  # no skills row to put it in
    _, keyword = keyword_hits(tree_text(tree, include_hidden=False) + "\n" + term, reqs)
    if keyword is None:
        return 0
    return round(combine(keyword, now.parse_score, now.title_found)) - now.score

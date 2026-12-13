"""The keyword picker (D-88): one card listing the posting's terms the resume doesn't show.

A yes/no card per missing skill is too slow, so the user ticks, in one place, every term they have
really used. Each tick is a confirmed answer (`skill:<term>` = yes, saved for later runs), so it
becomes a fact and REVISED.md §1 holds: a ticked skill is the user's own claim, an unticked one is
never written. Ticked terms then reach the page through the usual guarded paths: the job wording
step adds them to a skills row.

Never offered: a requirement that wants years or professional use (a tick can't show those, the
same rule as `apply_answers`), a degree, credential or knockout, a term the user already said
no to, or a phrase rather than a skill name.
"""

from collections.abc import Mapping, Sequence

from shortlist.docmodel.models import ContentTree
from shortlist.docmodel.text import tree_text
from shortlist.tailor.ats import ats_score, combine, keyword_hits
from shortlist.tailor.claim_map import PROFESSIONAL, SavedAnswer, skill_key
from shortlist.tailor.facts import is_yes
from shortlist.tailor.jd import in_text
from shortlist.tailor.mirror import is_skill_term
from shortlist.tailor.types import Card, ClaimItem, KeywordOption, Requirement

KEY = "keywords"  # the card's key; each tick is saved under its own skill:<term> key
MAX_OPTIONS = 16
QUESTION = "Which of these have you used? Tick only what you could talk about in an interview."


def _eligible(req: Requirement) -> bool:
    """A plain skill a tick can show: not a degree, credential, domain or experience requirement,
    not a knockout, no years and no professional use."""
    return (
        req.kind == "skill" and not req.knockout and bool(req.terms) and req.years is None
        and not PROFESSIONAL.search(req.text)
    )  # fmt: skip


def _offerable(term: str, req: Requirement) -> bool:
    """A short skill name of this requirement (the job wording step's own test)."""
    return is_skill_term(term, req)


def options(
    reqs: Sequence[Requirement], items: Sequence[ClaimItem], saved: Sequence[SavedAnswer],
    tree: ContentTree, title: str | None = None,
) -> list[KeywordOption]:  # fmt: skip
    """The terms to offer, must-haves first, each with the points it alone would add."""
    state = {i.requirement_id: i.state for i in items}
    said_no = {a.key for a in saved if a.key.startswith("skill:") and not is_yes(a.value, a.key)}
    text = tree_text(tree, include_hidden=False)
    now = ats_score(tree, reqs, title)
    out: list[KeywordOption] = []
    seen: set[str] = set()
    for req in sorted(reqs, key=lambda r: r.priority != "must"):
        if state.get(req.id) == "met" or not _eligible(req):
            continue
        if any(in_text(t, text) for t in req.terms):
            continue  # already on the page
        for term in req.terms:
            if not _offerable(term, req) or term.lower() in seen or skill_key(term) in said_no:
                continue
            seen.add(term.lower())
            _, keyword = keyword_hits(text + "\n" + term, reqs)
            gain = round(combine(keyword, now.parse_score, now.title_found)) - now.score
            out.append(KeywordOption(term=term, requirement_id=req.id, priority=req.priority,
                                     gain=max(gain, 0)))  # fmt: skip
    return out[:MAX_OPTIONS]


CARD_ID = "kw"


def keyword_card(opts: Sequence[KeywordOption]) -> Card | None:
    if not opts:
        return None
    return Card(
        id=CARD_ID, type="keywords", question=QUESTION, key=KEY, options=list(opts),
        why="Ticked skills go into your skills section. Unticked ones never do.",
    )  # fmt: skip


def apply_picks(
    reqs: Sequence[Requirement], items: Sequence[ClaimItem], picked: Mapping[str, str]
) -> list[ClaimItem]:
    """`picked` maps a ticked term (lower case) to its answer fact id. A requirement that isn't met
    and has a ticked term becomes met, citing those facts. Ineligible ones are left alone."""
    by_req = {r.id: r for r in reqs}
    out: list[ClaimItem] = []
    for item in items:
        req = by_req.get(item.requirement_id)
        ticked = [
            picked[t.lower()] for t in (req.terms if req else [])
            if t.lower() in picked and req is not None and _offerable(t, req)
        ]  # fmt: skip
        if item.state == "met" or req is None or not ticked or not _eligible(req):
            out.append(item)
            continue
        cited = list(dict.fromkeys([*item.fact_ids, *ticked]))
        out.append(item.model_copy(update={
            "state": "met", "match": "direct", "fact_ids": cited,
            "rationale": "the user ticked it in the keyword picker"}))  # fmt: skip
    return out


def with_picker(cards: Sequence[Card], picker: Card | None) -> list[Card]:
    """The picker first; a yes/no card about a requirement the picker already offers is dropped
    (one question per requirement)."""
    if picker is None:
        return list(cards)
    offered = {o.requirement_id for o in picker.options}
    rest = [c for c in cards if not (c.type == "yes_no" and c.requirement_id in offered)]
    return [picker, *rest]


def anchor(term: str) -> str:
    """The code-built words of a tick's fact (never the model's)."""
    return f"Have you used {term}?"


def ticked(card: Card, value: object) -> list[str]:
    """The ticked terms that the card really offered, in its order."""
    if not isinstance(value, list):
        return []
    want = {str(v).strip().lower() for v in value}
    return [o.term for o in card.options if o.term.lower() in want]

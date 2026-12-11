"""The claim map and its guard (M3-T5; docs/TAILORING_PIPELINE.md → claim_map, guard_claims).

A model labels each requirement `met`, `confirm` or `gap` and cites fact ids. **`guard_claims`
decides what stands** (REVISED.md §1: no fabrication):

- a `met` item needs cited facts that really show the requirement's skill (the same skill, a
  listed specific -> general equivalent, or the skill in the quote itself by the strict matcher);
  an item about years needs facts whose role periods add up to that many years (the trap
  requirement, "3+ years", can't be met by "2 years" in a bullet);
- an item that fails is downgraded to `confirm` (an adjacent skill exists) or `gap`, never kept;
- cited ids that aren't facts are dropped; a requirement the model skipped becomes a `gap`;
- skills the user answered "no" or skipped never come back as a question, and never as a claim.

Cards are built by code, not by the model: skill confirmations from `confirm` items, metric cards
for the most relevant bullets with no number, ownership cards for ambiguous verbs. Metric and
ownership cards are only about real bullets (`card_nodes`): never a skills row, an entry line or a
tech list. They are ranked
`priority weight x relevance x novelty` and capped at 5; a skipped card means "do not claim".
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from shortlist.docmodel.models import ContentTree, Node
from shortlist.docmodel.text import node_text
from shortlist.llm.port import ModelPort, PromptRef, RunCtx
from shortlist.rules import canon
from shortlist.tailor.facts import facts_by_id, is_yes
from shortlist.tailor.types import (
    Card,
    ClaimItem,
    ClaimState,
    Fact,
    Match,
    Requirement,
)

PROMPT = PromptRef(name="claim_map")
MAX_CARDS = 5  # docs/TAILORING_PIPELINE.md → Card ranking and limits
METRIC_CARDS = 3  # bullets offered a "put a number on it" card
WEIGHT = {"must": 3, "nice": 1}
SNIPPET_CHARS = 60
CONTEXT_CHARS = 160  # the bullet shown under a metric or ownership question
MIN_PROSE_WORDS = 3  # a bullet needs this many ordinary words to be asked about (not a tech list)
METRIC_QUESTION = "Can you add a number to this? How many, how much, or how much faster?"
METRIC_HINT = "For example: users, teams, hours saved or % faster. Rough is fine, like 'about 40%'."
OWN_QUESTION = "What was your own part in this? Say what you did yourself."
OWN_HINT = "For example: wrote the backend, led the testing, or designed the database."
OWNERSHIP_VERBS = re.compile(
    r"^\s*(?:help(?:ed|s|ing)?|work(?:ed|s|ing)?\s+on|contribut(?:ed|es|ing)|assist(?:ed|s|ing)?|"
    r"support(?:ed|s|ing)?|participat(?:ed|es|ing)|involved\s+in)\b",
    re.IGNORECASE,
)
YEAR = re.compile(r"(?:19|20)\d\d")
PROFESSIONAL = re.compile(r"\b(?:professional|production|commercial|industry)\b", re.IGNORECASE)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
DATE = re.compile(r"(?:\b([A-Za-z]{3,9})\.?,?\s+)?\b((?:19|20)\d\d)\b")
CURRENT = re.compile(r"\b(?:present|current|now|ongoing|to date|till date)\b", re.IGNORECASE)
EXPERIENCE_KINDS = frozenset({"role", "achievement", "project", "skill_use", "scope"})


class ModelClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requirement_id: str
    state: ClaimState
    match: Match = "none"
    fact_ids: list[str] = Field(default_factory=list, max_length=12)
    rationale: str = Field(default="", max_length=160)
    gap_suggestion: str | None = Field(default=None, max_length=120)
    relevance: float = Field(default=0.5, ge=0.0, le=1.0)


class ClaimMapOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[ModelClaim] = Field(max_length=60)


@dataclass(frozen=True)
class SavedAnswer:
    key: str  # skill:<canonical lower> | metric:<resume>:<node> | own:<resume>:<node>
    value: bool | float | str | None  # None: the user skipped
    question: str = ""


@dataclass(frozen=True)
class Guarded:
    items: list[ClaimItem]
    relevance: dict[str, float]  # requirement id -> 0..1
    downgraded: int  # items the guard changed


def skill_key(skill: str) -> str:
    return f"skill:{skill.strip().lower()}"


def render_requirements(reqs: Sequence[Requirement]) -> str:
    return "\n".join(
        f"[{r.id}] {r.priority} · {r.kind} · {r.text}"
        + (f" · terms: {', '.join(r.terms)}" if r.terms else "")
        + (f" · {r.years}+ years" if r.years else "")
        for r in reqs
    )


def render_facts(facts: Sequence[Fact]) -> str:
    return "\n".join(
        f"[{f.id}] {f.kind}: {f.text}" + (f" (skills: {', '.join(f.skills)})" if f.skills else "")
        for f in facts
    )


def render_answers(answers: Sequence[SavedAnswer]) -> str:
    if not answers:
        return "(none)"
    shown = {True: "yes", False: "no", None: "skipped"}
    return "\n".join(
        f"{a.key} = {shown[a.value] if isinstance(a.value, bool) or a.value is None else a.value}"
        for a in answers
    )


async def claim_map(
    port: ModelPort,
    reqs: Sequence[Requirement],
    facts: Sequence[Fact],
    answers: Sequence[SavedAnswer],
    *,
    run: RunCtx,
    this_year: int | None = None,
) -> Guarded:
    out = await port.structured(
        "plan", PROMPT,
        {"requirements": render_requirements(reqs), "facts": render_facts(facts),
         "answers": render_answers(answers)},
        ClaimMapOutput, run=run,
    )  # fmt: skip
    return guard_claims(reqs, facts, out.items, answers, this_year=this_year)


# ---------------------------------------------------------------------------- the guard


def _months(period: str, this_year: int, this_month: int) -> tuple[int, int] | None:
    """(start, end) of a period in months since year 0. A year with no month is read against the
    person: a start in December and an end in January, so the span is never over-counted."""
    found = [(m.group(1), int(m.group(2))) for m in DATE.finditer(period)]
    parsed: list[tuple[int, bool]] = []
    for mon, year in found:
        known = bool(mon) and mon[:3].lower() in MONTHS
        parsed.append((year * 12 + (MONTHS.index(mon[:3].lower()) if known else 0), known))
    if CURRENT.search(period):
        parsed.append((this_year * 12 + this_month - 1, True))
    if len(parsed) < 2:
        return None
    lo, hi = min(parsed), max(parsed)
    start = lo[0] if lo[1] else lo[0] + 11  # year only: December
    end = hi[0]  # a year with no month counts as its January
    return (start, end) if end > start else None


def years_covered(facts: Sequence[Fact], this_year: int, this_month: int = 1) -> int:
    """Whole years of experience the facts' entry periods add up to (overlaps counted once). It
    rounds down, and a period with only years counts from its last month to its first."""
    spans = sorted(
        s for p in {f.period for f in facts if f.period}
        if (s := _months(p, this_year, this_month)) is not None
    )  # fmt: skip
    total, end = 0, None
    for lo, hi in spans:
        if end is None or lo > end:
            total += hi - lo
            end = hi
        elif hi > end:
            total += hi - end
            end = hi
    return total // 12


def skill_shown(skill: str, fact: Fact) -> bool:
    """Whether `fact` shows `skill`: the same skill, a listed specific -> general equivalent
    (by the fact's skills or by the equivalent's name in its quote), or the skill in the quote by
    the strict matcher (never `Go` in prose, D-44)."""
    if any(canon.equivalent(skill, have) for have in fact.skills):
        return True
    for specific, generals in canon.EQUIVALENTS.items():
        if skill.strip().lower() in generals and canon.supports(
            fact.text, specific, context="prose"
        ):
            return True
    other = canon.other_form(skill)  # "ML" shown by "machine learning" and back (D-87)
    for form in (skill, other) if other else (skill,):
        try:
            if canon.supports(fact.text, form, context="prose"):
                return True
        except ValueError:
            continue
    return False


def _supported(req: Requirement, cited: Sequence[Fact]) -> bool:
    if req.skills:
        # a posting's skill list is mostly alternatives and examples, so one shown is enough; the
        # page still names only what a cited fact shows (edits.vet)
        return any(skill_shown(s, f) for s in req.skills for f in cited)
    wanted = {
        "education": {"education"},
        "credential": {"credential"},
        "experience": EXPERIENCE_KINDS,
    }.get(req.kind)
    return any(wanted is None or f.kind in wanted for f in cited)


def _answered_no(req: Requirement, answers: Mapping[str, SavedAnswer]) -> bool:
    keys = [skill_key(s) for s in req.skills]
    return bool(keys) and all(k in answers and not is_yes(answers[k].value, k) for k in keys)


def guard_claims(
    reqs: Sequence[Requirement],
    facts: Sequence[Fact],
    items: Sequence[ModelClaim],
    answers: Sequence[SavedAnswer],
    *,
    this_year: int | None = None,
) -> Guarded:
    today = date.today()
    this_month = today.month if this_year is None else 1  # a fixed year reads conservatively
    this_year = this_year or today.year
    known = facts_by_id(facts)
    by_req: dict[str, ModelClaim] = {}
    for item in items:
        by_req.setdefault(item.requirement_id, item)  # one item per requirement: the first
    saved = {a.key: a for a in answers}
    out: list[ClaimItem] = []
    relevance: dict[str, float] = {}
    downgraded = 0
    for req in reqs:
        raw = by_req.get(req.id)
        if raw is None:
            out.append(ClaimItem(requirement_id=req.id, state="gap", match="none", fact_ids=[],
                                 rationale="not assessed"))  # fmt: skip
            relevance[req.id] = 0.0
            downgraded += 1
            continue
        relevance[req.id] = raw.relevance
        ids = [i for i in dict.fromkeys(raw.fact_ids) if i in known]
        cited = [known[i] for i in ids]
        state, match = raw.state, raw.match
        if state == "met":
            years_ok = req.years is None or years_covered(cited, this_year, this_month) >= req.years
            # professional or production use can't rest on a side-project or context statement
            real = not PROFESSIONAL.search(req.text) or any(f.source == "resume" for f in cited)
            if not (cited and _supported(req, cited) and years_ok and real):
                state = "confirm" if (match == "adjacent" and years_ok and cited) else "gap"
        if state == "confirm" and not cited:
            state = "gap"
        if state != "met" and _answered_no(req, saved):
            state = "gap"  # the user already said no or skipped: never ask again, never claim
        if state == "gap":
            match = "none"
        changed = state != raw.state
        downgraded += changed
        out.append(
            ClaimItem(
                requirement_id=req.id, state=state, match=match,
                fact_ids=ids if state != "gap" else [],
                rationale=raw.rationale if not changed else f"checked: {state}"[:160],
                gap_suggestion=raw.gap_suggestion if state == "gap" else None,
            )
        )  # fmt: skip
    return Guarded(out, relevance, downgraded)


# ---------------------------------------------------------------------------- cards


def _snippet(text: str, limit: int = SNIPPET_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


_WORD = re.compile(r"(?<![\w/.#+])[a-z][a-z'\-]*(?![\w/.#+])")


def prose_words(text: str) -> int:
    """Ordinary lowercase words in `text`, skill names aside: "Python Java SQL" and "FastAPI, Flask,
    Spring Boot, REST APIs" have none; "Built the billing service for clients" has four."""
    rest = text
    for term in canon.find_terms(text, canon.CANONICAL_TERMS, context="skills"):
        rest = canon.term_pattern(term, guard_short=False).sub(" ", rest)
    return len(_WORD.findall(rest))


def card_nodes(tree: ContentTree) -> dict[str, str]:
    """Bullets a metric or ownership card may ask about (node id -> its text): visible bullets
    with real prose. Skills rows, entry lines, paragraphs and tech lists are never asked about."""
    out: dict[str, str] = {}

    def visit(node: Node) -> None:
        if node.hidden:
            return
        if node.kind == "bullet":
            text = " ".join(node_text(node).split())
            if prose_words(text) >= MIN_PROSE_WORDS:
                out[node.id] = text
        for child in node.children:
            visit(child)

    visit(tree.root)
    return out


def build_cards(
    reqs: Sequence[Requirement],
    facts: Sequence[Fact],
    guarded: Guarded,
    answers: Sequence[SavedAnswer],
    *,
    resume_id: str,
    bullets: Mapping[str, str],
    cap: int = MAX_CARDS,
) -> list[Card]:
    """Cards worth asking, ranked and capped. Built by code from the guarded map. `bullets` is
    `card_nodes(tree)`: metric and ownership cards are only about those."""
    saved = {a.key for a in answers}
    by_req = {r.id: r for r in reqs}
    known = facts_by_id(facts)
    cands: list[tuple[Card, int, float]] = []  # (card, priority weight, tie rank)

    def add(card: Card, weight: int, relevance: float, kind_rank: int) -> None:
        if card.key in saved or any(card.key == c.key for c, _, _ in cands):
            return  # novelty 0
        cands.append((card.model_copy(update={"value": round(weight * relevance, 4)}), weight,
                      kind_rank))  # fmt: skip

    for item in guarded.items:
        req = by_req[item.requirement_id]
        rel = guarded.relevance.get(req.id, 0.0)
        if item.state == "confirm" and req.skills:
            skill = req.skills[0]
            question = f"Have you used {skill}, even in a side project?"
            card = Card(
                id="", type="yes_no", question=question[:120], key=skill_key(skill),
                why=f"Lets your resume mention {skill} if you have."[:100], requirement_id=req.id,
            )  # fmt: skip
            add(card, WEIGHT[req.priority], rel, 1)
    # metric and ownership cards: bullets behind `met` items
    node_rel: dict[str, tuple[float, int]] = {}
    for item in guarded.items:
        if item.state != "met":
            continue
        req = by_req[item.requirement_id]
        for fid in item.fact_ids:
            fact = known[fid]
            if fact.node_id is not None and fact.node_id in bullets and fact.source == "resume":
                rel, weight = node_rel.get(fact.node_id, (0.0, 0))
                node_rel[fact.node_id] = (
                    max(rel, guarded.relevance.get(req.id, 0.0)), max(weight, WEIGHT[req.priority])
                )  # fmt: skip
    facts_of_node: dict[str, list[Fact]] = {}
    for f in facts:
        if f.node_id and f.source == "resume":
            facts_of_node.setdefault(f.node_id, []).append(f)
    ranked_nodes = sorted(node_rel, key=lambda n: (-node_rel[n][0] * node_rel[n][1], n))
    metric_left = METRIC_CARDS
    for node_id in ranked_nodes:
        group = facts_of_node.get(node_id, [])
        if not group:
            continue
        rel, weight = node_rel[node_id]
        text = bullets[node_id]
        context = _snippet(text, CONTEXT_CHARS)
        if OWNERSHIP_VERBS.match(text):
            card = Card(
                id="", type="short_text", key=f"own:{resume_id}:{node_id}", node_id=node_id,
                question=OWN_QUESTION, context=context, hint=OWN_HINT,
                why="Lets the bullet say what you did.",
            )  # fmt: skip
            add(card, weight, rel, 2)
        elif metric_left > 0 and not any(f.numbers for f in group):
            metric_left -= 1
            card = Card(
                id="", type="number", key=f"metric:{resume_id}:{node_id}", node_id=node_id,
                question=METRIC_QUESTION, context=context, hint=METRIC_HINT,
                why="Adds a result to this bullet.",
            )  # fmt: skip
            add(card, weight, rel, 0)
    cands.sort(key=lambda c: (-c[0].value, 0 if c[1] == WEIGHT["must"] else 1, c[2], c[0].key))
    return [
        c.model_copy(update={"id": f"c{n}"}) for n, (c, _, _) in enumerate(cands[:cap], start=1)
    ]


# ---------------------------------------------------------------------------- answers


def apply_answers(
    reqs: Sequence[Requirement],
    items: Sequence[ClaimItem],
    answers: Mapping[str, SavedAnswer],
    answer_fact_ids: Mapping[str, str],
) -> list[ClaimItem]:
    """After the user answers: a `confirm` item goes to `met` when every skill the requirement
    names was answered yes (citing the answer's fact), and to `gap` on a no or a skip. Items that
    were `met` or `gap` already are untouched. `answer_fact_ids` maps a card key to its fact id."""
    by_req = {r.id: r for r in reqs}
    out: list[ClaimItem] = []
    for item in items:
        req = by_req[item.requirement_id]
        keys = [skill_key(s) for s in req.skills]
        if item.state != "confirm" or not keys or not any(k in answers for k in keys):
            out.append(item)
            continue
        said_yes = [
            k
            for k in keys
            if answers.get(k) and is_yes(answers[k].value, k) and k in answer_fact_ids
        ]
        if req.years is not None or PROFESSIONAL.search(req.text):
            # A yes to "even in a side project" can't show years or professional use (the trap).
            out.append(item.model_copy(update={"state": "gap", "match": "none", "fact_ids": []}))
        elif len(said_yes) == len(keys):
            cited = list(dict.fromkeys([*item.fact_ids, *(answer_fact_ids[k] for k in said_yes)]))
            out.append(
                item.model_copy(update={"state": "met", "match": "direct", "fact_ids": cited})
            )
        else:
            out.append(item.model_copy(update={"state": "gap", "match": "none", "fact_ids": []}))
    return out

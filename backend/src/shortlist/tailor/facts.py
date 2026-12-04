"""Facts: what the user has shown, each anchored to the words it quotes (M3-T2;
docs/TAILORING_PIPELINE.md → Fact rules).

A model proposes `node_id` + `quote` + `kind` + `skills`; **code** decides what stands:

1. *Anchoring.* A resume or context fact's quote must occur in its source after whitespace
   normalisation, and its span says where. An unanchored fact is dropped, never repaired.
2. *Canonical skills.* Skills are those the strict matcher (`canon.supports`) finds in the quote,
   whatever the model said, plus the model's skills the quote really shows; spelled canonically.
3. *Numbers* are read from the quote by code, as written.
4. *Answers are facts.* A confirmed card answer becomes a fact with `source="answer"`.

Only visible nodes count (a hidden bullet is not a claim the user stands behind now). Names,
contacts and section titles are not facts. A skipped card makes no fact (REVISED.md §1).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from shortlist.docmodel.models import ContentTree, Node
from shortlist.docmodel.text import node_text
from shortlist.llm.port import ModelPort, PromptRef, RunCtx
from shortlist.logs import get_logger
from shortlist.rules import canon
from shortlist.tailor.types import Card, Fact, FactKind

log = get_logger(__name__)

PROMPT = PromptRef(name="extract_facts")
MAX_FACTS = 120  # a resume has fewer claims than this; more means the model is padding
FACT_NODE_KINDS = frozenset({"entry", "bullet", "paragraph", "skills_row"})
NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|[KkMmBb]\b|x\b|\+))?")


class RawFact(BaseModel):
    """One proposed fact. The quote must appear in the node; code checks it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    node_id: str
    quote: str = Field(min_length=1, max_length=400)
    kind: FactKind = "other"
    skills: list[str] = Field(default_factory=list, max_length=20)


class FactsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    facts: list[RawFact] = Field(max_length=MAX_FACTS)


@dataclass(frozen=True)
class ExtractResult:
    facts: list[Fact]
    dropped: int  # proposals that failed anchoring or were duplicates


def normalise(text: str) -> str:
    return " ".join(text.split())


def plain_text(node: Node) -> str:
    """The text a fact may quote from a node, whitespace-normalised."""
    return normalise(node_text(node))


def fact_nodes(tree: ContentTree) -> list[tuple[Node, str | None]]:
    """(node, the dates of its entry) for every visible node that can hold a fact."""
    out: list[tuple[Node, str | None]] = []

    def visit(node: Node, period: str | None) -> None:
        if node.hidden:
            return
        if node.kind == "entry":
            period = node.fields.get("dates") or period
        if node.kind in FACT_NODE_KINDS and plain_text(node):
            out.append((node, period))
        for child in node.children:
            visit(child, period)

    for top in tree.root.children:
        if top.kind == "section":
            visit(top, None)
    return out


def render_content(nodes: Sequence[tuple[Node, str | None]]) -> str:
    """`[s2.e1.b1] Built a thing`: one line per node, as the prompt reads it."""
    return "\n".join(f"[{n.id}] {plain_text(n)}" for n, _ in nodes)


def numbers_in(text: str) -> list[str]:
    seen: list[str] = []
    for m in NUMBER.finditer(text):
        token = m.group().strip()
        if token not in seen:
            seen.append(token)
    return seen


def skills_in(quote: str, proposed: Sequence[str], *, context: canon.Context) -> list[str]:
    """Canonical skills a quote shows: strict vocabulary matches, plus proposals the strict
    matcher confirms. A proposal the quote doesn't show is dropped."""
    found: list[str] = list(canon.find_terms(quote, canon.CANONICAL_TERMS, context=context))
    for term in proposed:
        for name in canon.canonical_skills(term):
            try:
                shown = canon.supports(quote, name, context=context)
            except ValueError:  # a token the matcher refuses (empty, odd symbols)
                continue
            if shown and name not in found:
                found.append(name)
    return found


def anchor(
    raw: RawFact, node: Node, period: str | None, fact_id: str
) -> Fact | None:  # fmt: skip
    """The fact for `raw`, or None when its quote isn't in the node's text."""
    text = plain_text(node)
    quote = normalise(raw.quote)
    start = text.find(quote)
    if not quote or start < 0:
        return None
    if node.items:  # a skills row or a tech list: the items are the skills, as written
        shown = [i for i in node.items if normalise(i) and normalise(i) in quote]
        skills = [name for item in shown for name in canon.canonical_skills(item)]
    else:
        skills = skills_in(quote, raw.skills, context="prose")
    return Fact(
        id=fact_id, kind=raw.kind, text=quote, source="resume", node_id=node.id,
        span=(start, start + len(quote)), skills=list(dict.fromkeys(skills)),
        numbers=numbers_in(quote), period=period,
    )  # fmt: skip


async def extract_resume_facts(port: ModelPort, tree: ContentTree, *, run: RunCtx) -> ExtractResult:
    """One model call for the whole resume; every fact is anchored or dropped."""
    nodes = fact_nodes(tree)
    if not nodes:
        return ExtractResult([], 0)
    out = await port.structured(
        "extract", PROMPT, {"content": render_content(nodes)}, FactsOutput, run=run
    )
    by_id = {n.id: (n, period) for n, period in nodes}
    facts: list[Fact] = []
    seen: set[tuple[str, tuple[int, int]]] = set()
    dropped = 0
    for raw in out.facts:
        target = by_id.get(raw.node_id)
        fact = anchor(raw, target[0], target[1], f"f_{len(facts) + 1}") if target else None
        if fact is None or fact.node_id is None or fact.span is None:
            dropped += 1
            continue
        if (fact.node_id, fact.span) in seen:
            dropped += 1
            continue
        seen.add((fact.node_id, fact.span))
        facts.append(fact)
    if dropped:
        log.info("facts.dropped", count=dropped)
    return ExtractResult(facts, dropped)


async def extract_context_facts(
    port: ModelPort, context: str, *, first_id: int, run: RunCtx
) -> ExtractResult:  # fmt: skip
    """Facts from the user's context text (source `context`), anchored in that text."""
    text = normalise(context)
    if not text:
        return ExtractResult([], 0)
    out = await port.structured(
        "extract", PROMPT, {"content": f"[context] {text}"}, FactsOutput, run=run
    )
    facts: list[Fact] = []
    seen: set[tuple[int, int]] = set()
    dropped = 0
    for raw in out.facts:
        quote = normalise(raw.quote)
        start = text.find(quote)
        if not quote or start < 0 or (start, start + len(quote)) in seen:
            dropped += 1
            continue
        seen.add((start, start + len(quote)))
        facts.append(
            Fact(
                id=f"f_{first_id + len(facts)}", kind=raw.kind, text=quote, source="context",
                span=(start, start + len(quote)),
                skills=skills_in(quote, raw.skills, context="prose"), numbers=numbers_in(quote),
            )
        )  # fmt: skip
    return ExtractResult(facts, dropped)


def answer_fact(card: Card, value: str | float | bool, *, fact_id: str, answer_id: str) -> Fact:
    """A confirmed card answer as a fact. `text` is built from the question and the value."""
    said = ("yes" if value else "no") if isinstance(value, bool) else str(value)
    kind: FactKind = "metric" if card.type == "number" else "skill_use"
    skill = card.key.removeprefix("skill:") if card.key.startswith("skill:") else None
    text = f"{card.question} {said}"
    return Fact(
        id=fact_id, kind=kind, text=text, source="answer", node_id=card.node_id,
        answer_id=answer_id, skills=[skill] if skill and value is True else [],
        numbers=numbers_in(said) if card.type == "number" else [],
    )  # fmt: skip


def facts_by_id(facts: Sequence[Fact]) -> dict[str, Fact]:
    return {f.id: f for f in facts}

"""Card wording (docs/TAILORING_PIPELINE.md → Card ranking and limits): the model words the metric
and ownership questions for the bullet they are about; **code** still decides which cards are
asked, and keeps its own wording whenever the model's breaks a rule:

- the model can't add, drop or reorder cards (an unknown key is ignored);
- a question holds no digit, and the question and hint name no technology the bullet doesn't;
- a unit is one of `CARD_UNITS`, and only on a number card.

The wording is display text only: an answer's fact is built from the bullet (`card_anchor`), never
from it. A model failure here keeps the code wording (it is not resume content, D-78).
"""

import re
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from shortlist.llm.errors import LLMError
from shortlist.llm.port import ModelPort, PromptRef, RunCtx
from shortlist.logs import get_logger
from shortlist.rules import canon
from shortlist.tailor.types import CARD_UNITS, Card

log = get_logger(__name__)

PROMPT = PromptRef(name="card_wording")
_DIGIT = re.compile(r"\d")


class WordedCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    card_key: str
    question: str = Field(min_length=1, max_length=120)
    hint: str | None = Field(default=None, max_length=100)
    unit: str | None = None


class CardWordingOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[WordedCard] = Field(max_length=10)


def _worded(card: Card) -> bool:
    return card.context is not None and card.type in ("number", "short_text")


def render_cards(cards: Sequence[Card]) -> str:
    return "\n".join(f"{c.key} · {c.type} · bullet: {c.context}" for c in cards if _worded(c))


def wording_ok(card: Card, item: WordedCard) -> bool:
    """Whether the model's wording may replace the code's for `card`."""
    question = " ".join(item.question.split())
    if not question or _DIGIT.search(question):
        return False
    if item.unit is not None and (card.type != "number" or item.unit not in CARD_UNITS):
        return False
    bullet = card.context or ""
    said = f"{question} {item.hint or ''}"
    return all(canon.mentions(bullet, t) for t in canon.find_mentions(said, canon.CANONICAL_TERMS))


def apply_wording(cards: Sequence[Card], items: Sequence[WordedCard]) -> list[Card]:
    by_key: dict[str, WordedCard] = {}
    for item in items:
        by_key.setdefault(item.card_key, item)
    out: list[Card] = []
    for card in cards:
        found = by_key.get(card.key)
        if found is None or not _worded(card) or not wording_ok(card, found):
            out.append(card)
            continue
        update: dict[str, object] = {"question": " ".join(found.question.split())}
        if found.hint:
            update["hint"] = " ".join(found.hint.split())
        if card.type == "number":
            update["unit"] = found.unit
        out.append(card.model_copy(update=update))
    return out


async def word_cards(port: ModelPort, cards: Sequence[Card], *, run: RunCtx) -> list[Card]:
    """`cards` with the model's wording where it passes `wording_ok`. One call, only when a metric
    or ownership card is asked."""
    if not any(_worded(c) for c in cards):
        return list(cards)
    try:
        out = await port.structured(
            "plan", PROMPT, {"cards": render_cards(cards)}, CardWordingOutput, run=run
        )
    except LLMError as exc:
        log.warning("cards.wording_failed", code=exc.code)
        return list(cards)
    worded = apply_wording(cards, out.items)
    kept = sum(a.question == b.question for a, b in zip(cards, worded, strict=True) if _worded(a))
    if kept:
        log.info("cards.wording_kept_code", count=kept)
    return worded

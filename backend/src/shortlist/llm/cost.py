"""Cost of a call from `prices.yaml` (docs/LLM.md). Prices are read once and never hard-coded."""

from datetime import UTC, date, datetime, time
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

PRICES_FILE = Path(__file__).with_name("prices.yaml")
TOKENS_PER_PRICE_UNIT = 1_000_000  # prices are USD per 1M tokens
MONDAY_TO_FRIDAY = range(0, 5)


class ModelPrice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    in_hit: float
    in_miss: float
    out: float


class Prices(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checked_on: date
    source_url: str
    peak_hours_utc: list[str]
    off_peak_factor: float
    models: dict[str, ModelPrice]


@cache
def prices() -> Prices:
    return Prices.model_validate(yaml.safe_load(PRICES_FILE.read_text(encoding="utf-8")))


def _window(text: str) -> tuple[time, time]:
    start, end = text.split("-")
    return time.fromisoformat(start), time.fromisoformat(end)


def is_peak(at: datetime) -> bool:
    at = at.astimezone(UTC)
    if at.weekday() not in MONDAY_TO_FRIDAY:
        return False
    return any(_window(w)[0] <= at.time() < _window(w)[1] for w in prices().peak_hours_utc)


def call_cost(
    model: str, *, tokens_hit: int, tokens_miss: int, tokens_out: int, at: datetime | None = None
) -> float:
    """USD for one call. An unknown model is an error: a call must never go unpriced."""
    table = prices()
    if model not in table.models:
        raise KeyError(f"no price for model {model!r} in llm/prices.yaml")
    p = table.models[model]
    usd = (
        tokens_hit * p.in_hit + tokens_miss * p.in_miss + tokens_out * p.out
    ) / TOKENS_PER_PRICE_UNIT
    factor = 1.0 if is_peak(at or datetime.now(UTC)) else table.off_peak_factor
    return round(usd * factor, 6)

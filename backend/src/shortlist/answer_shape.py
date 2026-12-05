"""The shape a card answer must have (API.md → Tailor runs). Shared by the API, which refuses a
wrong answer, and the tailor code, which builds facts from answers; it imports nothing."""

import math
import re

NOTE_MAX = 300  # characters in the "something else" box of a yes/no or number card
SHORT_TEXT_MAX = 300  # characters in a short-text card answer
METRIC_MAX = 1_000_000_000  # a number answer above this is a typo, not a result
NEGATIVE_NOTE = re.compile(r"^\s*[-\u2212]\s*\d")  # "-12": a result is never negative


def metric_number_ok(value: object) -> bool:
    """A number answer: finite, above zero and not absurd (never -12, 0, NaN or 1e300)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return math.isfinite(value) and 0 < value <= METRIC_MAX


def note_ok(value: object) -> bool:
    """A "something else" note: the user's own words, short, not a negative number."""
    return (
        isinstance(value, str)
        and 0 < len(value.strip()) <= NOTE_MAX
        and NEGATIVE_NOTE.match(value) is None
    )

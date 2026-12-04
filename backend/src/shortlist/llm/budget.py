"""Per-run limits on model use (docs/LLM.md → Budgets).

A `Budget` is shared by every call of one run. `check()` runs before a call and raises
`BudgetExceeded` when another call would break a limit; `charge()` adds what a call used. The
limits are named constants with their source (docs/LLM.md), not magic numbers.
"""

from dataclasses import dataclass

from shortlist.llm.errors import BudgetExceeded

# docs/LLM.md → Budgets (2026-11-27). Ingest is the replica path; tailor lands in M3.
INGEST_MAX_CALLS = 4
INGEST_MAX_OUTPUT_TOKENS = 12_000
INGEST_MAX_COST_USD = 0.03
TAILOR_MAX_CALLS = 10
TAILOR_MAX_OUTPUT_TOKENS = 20_000
TAILOR_MAX_COST_USD = 0.15


@dataclass
class Budget:
    max_calls: int
    max_output_tokens: int
    max_cost_usd: float
    calls: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    @classmethod
    def ingest(cls) -> "Budget":
        return cls(INGEST_MAX_CALLS, INGEST_MAX_OUTPUT_TOKENS, INGEST_MAX_COST_USD)

    @classmethod
    def tailor(cls) -> "Budget":
        return cls(TAILOR_MAX_CALLS, TAILOR_MAX_OUTPUT_TOKENS, TAILOR_MAX_COST_USD)

    def check(self, planned_output_tokens: int) -> None:
        """Raise `BudgetExceeded` if one more call (up to `planned_output_tokens` out) won't fit."""
        if self.calls + 1 > self.max_calls:
            raise BudgetExceeded(f"more than {self.max_calls} model calls")
        if self.output_tokens + planned_output_tokens > self.max_output_tokens:
            raise BudgetExceeded(f"more than {self.max_output_tokens} output tokens")
        if self.cost_usd >= self.max_cost_usd:
            raise BudgetExceeded(f"more than ${self.max_cost_usd:g} of model cost")

    def charge(self, output_tokens: int, cost_usd: float) -> None:
        self.calls += 1
        self.output_tokens += output_tokens
        self.cost_usd += cost_usd

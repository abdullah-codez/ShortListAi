"""ModelPort (docs/LLM.md): the only way the rest of the code asks a model for anything.

Callers ask for a **role** and a **prompt**, never a vendor model name. A call returns a validated
Pydantic object or raises one of the typed errors below; nothing here makes up output when a call
fails (CLAUDE.md invariant 6).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from shortlist.llm.budget import Budget
from shortlist.llm.errors import BudgetExceeded, InvalidOutput, LLMError, ModelUnavailable

Role = Literal["extract", "verify", "plan", "write"]
ROLES: tuple[Role, ...] = ("extract", "verify", "plan", "write")

T = TypeVar("T", bound=BaseModel)


class PromptRef(BaseModel):
    """Which prompt to run. `version=None` means the pinned version, else the highest."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    version: int | None = None


@dataclass(frozen=True)
class RunCtx:
    """What a call belongs to: ids for `llm_calls` and tracing, and the run's budget."""

    run_id: UUID | None = None
    resume_id: UUID | None = None
    user_id: UUID | None = None
    budget: Budget | None = field(default=None, compare=False)


class ModelPort(Protocol):
    async def structured(
        self,
        role: Role,
        prompt: PromptRef,
        inputs: Mapping[str, str],
        schema: type[T],
        *,
        images: Sequence[bytes] = (),
        run: RunCtx,
    ) -> T: ...


__all__ = [
    "ROLES", "BudgetExceeded", "InvalidOutput", "LLMError", "ModelPort", "ModelUnavailable",
    "PromptRef", "Role", "RunCtx",
]  # fmt: skip

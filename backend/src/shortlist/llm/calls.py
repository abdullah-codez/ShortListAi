"""One row per model call, metadata only (docs/DATA_MODEL.md `llm_calls`): never prompt or
response text."""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from shortlist.store.repos import llm_calls


@dataclass(frozen=True)
class CallRecord:
    role: str
    model: str
    prompt_name: str
    prompt_version: int
    tokens_in: int | None
    tokens_cached: int | None
    tokens_out: int | None
    cost_usd: float | None
    latency_ms: int
    ok: bool
    error_code: str | None
    run_id: UUID | None = None
    resume_id: UUID | None = None


Recorder = Callable[[CallRecord], Awaitable[None]]


async def no_record(_: CallRecord) -> None:
    """The recorder for code with no database (tests, scripts)."""


def db_recorder(
    connect: Callable[[], AbstractAsyncContextManager[AsyncConnection[Any]]],
) -> Recorder:
    """A recorder that writes each call to `llm_calls` on a fresh connection from `connect`."""

    async def record(call: CallRecord) -> None:
        async with connect() as conn:
            await llm_calls.insert(
                conn, run_id=call.run_id, resume_id=call.resume_id, role=call.role,
                model=call.model, prompt_name=call.prompt_name,
                prompt_version=call.prompt_version, tokens_in=call.tokens_in,
                tokens_cached=call.tokens_cached, tokens_out=call.tokens_out,
                cost_usd=call.cost_usd, latency_ms=call.latency_ms, ok=call.ok,
                error_code=call.error_code,
            )  # fmt: skip

    return record

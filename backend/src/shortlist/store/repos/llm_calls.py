"""`llm_calls`: one metadata row per model call (docs/DATA_MODEL.md). Never prompt or response
text. The table has no user data and is service-role only, so it takes no `user_id`."""

from uuid import UUID

from psycopg import AsyncConnection


async def insert(
    conn: AsyncConnection,
    *,
    run_id: UUID | None,
    resume_id: UUID | None,
    role: str,
    model: str,
    prompt_name: str,
    prompt_version: int,
    tokens_in: int | None,
    tokens_cached: int | None,
    tokens_out: int | None,
    cost_usd: float | None,
    latency_ms: int,
    ok: bool,
    error_code: str | None,
) -> None:
    await conn.execute(
        "insert into llm_calls (run_id, resume_id, role, model, prompt_name, prompt_version,"
        " tokens_in, tokens_cached, tokens_out, cost_usd, latency_ms, ok, error_code)"
        " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (run_id, resume_id, role, model, prompt_name, prompt_version, tokens_in, tokens_cached,
         tokens_out, cost_usd, latency_ms, ok, error_code),
    )  # fmt: skip

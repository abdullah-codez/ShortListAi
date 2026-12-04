"""The Postgres job queue (D-15): `jobs` rows claimed with `FOR UPDATE SKIP LOCKED`, woken by
`LISTEN/NOTIFY` on channel `jobs_<kind>`.

Payloads are validated by their models when read (`.claude/rules/database.md`); this module only
moves rows. Errors stored in `last_error` are codes and short reasons, never document text.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import JsonValue

JobKind = Literal["ingest", "tailor", "compile", "resume_cards"]
LAST_ERROR_MAX = 500  # characters kept in jobs.last_error
BACKOFF_BASE = timedelta(seconds=5)  # retry n waits BACKOFF_BASE * 2**(n-1)
# A `running` job whose worker hasn't finished in this long is assumed dead and is taken again
# (its attempt still counts) while attempts remain; after that it is failed (`reap_stale`). Well
# above the 20 s compile timeout and a model call's budget (D-54).
STALE_LOCK = timedelta(minutes=10)


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    payload: JsonValue
    attempts: int
    max_attempts: int
    locked_by: str


def channel(kind: JobKind) -> str:
    return f"jobs_{kind}"


async def enqueue(
    conn: AsyncConnection,
    kind: JobKind,
    payload: JsonValue,
    *,
    max_attempts: int = 3,
    run_after: timedelta | None = None,
) -> int:
    """Insert a queued job and wake listeners. Runs in the caller's transaction. `run_after` delays
    the job (the card timeout)."""
    row = await (
        await conn.execute(
            "insert into jobs (kind, payload, max_attempts, run_after)"
            " values (%s, %s, %s, now() + %s) returning id",
            (kind, Jsonb(payload), max_attempts, run_after or timedelta(0)),
        )
    ).fetchone()
    assert row is not None
    await conn.execute("select pg_notify(%s, %s)", (channel(kind), str(row[0])))
    return int(row[0])


async def claim(conn: AsyncConnection, kind: JobKind, worker: str) -> Job | None:
    """Take the oldest runnable job of `kind`, or None. Two workers never get the same job."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """
            update jobs set status = 'running', locked_by = %s, locked_at = now(),
                            attempts = attempts + 1, updated_at = now()
            where id = (
                select id from jobs
                where kind = %s and (
                    (status = 'queued' and run_after <= now())
                    or (status = 'running' and locked_at < now() - %s
                        and attempts < max_attempts)
                )
                order by run_after, id
                for update skip locked
                limit 1
            )
            returning id, kind, payload, attempts, max_attempts, locked_by
            """,
            (worker, kind, STALE_LOCK),
        )
        row = await cur.fetchone()
    if row is None:
        return None
    return _job(row)


def _job(row: dict[str, Any]) -> Job:
    return Job(
        row["id"], row["kind"], row["payload"], row["attempts"], row["max_attempts"],
        row["locked_by"],
    )  # fmt: skip


async def reap_stale(
    conn: AsyncConnection, kind: JobKind, *, scrub: Sequence[str] = ()
) -> list[Job]:
    """Fail `running` jobs whose worker died on their last attempt, and return them so the caller
    can tell their owners. Without this they would stay `running` forever."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """
            update jobs set status = 'failed', last_error = 'stale:attempts_exhausted',
                            locked_by = null, updated_at = now(), payload = payload - %s::text[]
            where id in (
                select id from jobs
                where kind = %s and status = 'running' and locked_at < now() - %s
                  and attempts >= max_attempts
                for update skip locked
            )
            returning id, kind, payload, attempts, max_attempts, '' as locked_by
            """,
            (list(scrub), kind, STALE_LOCK),
        )
        return [_job(row) for row in await cur.fetchall()]


# The update only applies while this worker still holds this attempt (D-54): a worker that
# overran STALE_LOCK and lost the job to another can't overwrite the new owner's state.
_FENCE = "id = %s and status = 'running' and locked_by = %s and attempts = %s"


async def complete(conn: AsyncConnection, job: Job, *, scrub: Sequence[str] = ()) -> bool:
    """Mark the job done and drop the payload keys in `scrub`. False if the lock was lost."""
    cur = await conn.execute(
        f"update jobs set status = 'done', locked_by = null, updated_at = now(), "  # noqa: S608
        f"payload = payload - %s::text[] where {_FENCE}",
        (list(scrub), job.id, job.locked_by, job.attempts),
    )
    return cur.rowcount == 1


async def fail(
    conn: AsyncConnection, job: Job, error: str, *, retry: bool, scrub: Sequence[str] = ()
) -> str | None:
    """Record a failure and return the new status, or None if the lock was lost. Retries back off
    while attempts remain; a final failure drops the payload keys in `scrub`."""
    final = not retry or job.attempts >= job.max_attempts
    status = "failed" if final else "queued"
    delay = BACKOFF_BASE * (2 ** (job.attempts - 1))
    cur = await conn.execute(
        f"""
        update jobs set status = %s, last_error = %s, locked_by = null, updated_at = now(),
                        run_after = case when %s then run_after else now() + %s end,
                        payload = case when %s then payload - %s::text[] else payload end
        where {_FENCE}
        """,  # noqa: S608 - _FENCE is a constant
        (status, error[:LAST_ERROR_MAX], final, delay, final, list(scrub),
         job.id, job.locked_by, job.attempts),
    )  # fmt: skip
    return status if cur.rowcount == 1 else None

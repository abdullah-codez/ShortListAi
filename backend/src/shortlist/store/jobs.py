"""The Postgres job queue (D-15): `jobs` rows claimed with `FOR UPDATE SKIP LOCKED`, woken by
`LISTEN/NOTIFY` on channel `jobs_<kind>`.

Payloads are validated by their models when read (`.claude/rules/database.md`); this module only
moves rows. Errors stored in `last_error` are codes and short reasons, never document text.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import JsonValue

JobKind = Literal["ingest", "tailor", "compile", "resume_cards"]
LAST_ERROR_MAX = 500  # characters kept in jobs.last_error
BACKOFF_BASE = timedelta(seconds=5)  # retry n waits BACKOFF_BASE * 2**(n-1)
# A `running` job whose worker hasn't finished in this long is assumed dead and is taken again
# (its attempt still counts). Well above the 20 s compile timeout and a model call's budget.
STALE_LOCK = timedelta(minutes=10)


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    payload: JsonValue
    attempts: int
    max_attempts: int


def channel(kind: JobKind) -> str:
    return f"jobs_{kind}"


async def enqueue(
    conn: AsyncConnection, kind: JobKind, payload: JsonValue, *, max_attempts: int = 3
) -> int:
    """Insert a queued job and wake listeners. Runs in the caller's transaction."""
    row = await (
        await conn.execute(
            "insert into jobs (kind, payload, max_attempts) values (%s, %s, %s) returning id",
            (kind, Jsonb(payload), max_attempts),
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
                    or (status = 'running' and locked_at < now() - %s)
                )
                order by run_after, id
                for update skip locked
                limit 1
            )
            returning id, kind, payload, attempts, max_attempts
            """,
            (worker, kind, STALE_LOCK),
        )
        row = await cur.fetchone()
    if row is None:
        return None
    return Job(row["id"], row["kind"], row["payload"], row["attempts"], row["max_attempts"])


async def complete(conn: AsyncConnection, job_id: int) -> None:
    await conn.execute(
        "update jobs set status = 'done', locked_by = null, updated_at = now() where id = %s",
        (job_id,),
    )


async def fail(conn: AsyncConnection, job: Job, error: str, *, retry: bool) -> str:
    """Record a failure and return the new status. Retries back off while attempts remain."""
    final = not retry or job.attempts >= job.max_attempts
    status = "failed" if final else "queued"
    delay = BACKOFF_BASE * (2 ** (job.attempts - 1))
    await conn.execute(
        """
        update jobs set status = %s, last_error = %s, locked_by = null, updated_at = now(),
                        run_after = case when %s then run_after else now() + %s end
        where id = %s
        """,
        (status, error[:LAST_ERROR_MAX], final, delay, job.id),
    )
    return status

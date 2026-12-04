"""Tailor runs, facts, saved answers and the daily quota (docs/DATA_MODEL.md). Every query takes
`user_id` and filters by it (SECURITY.md); another user's run reads as missing."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_RUN_COLUMNS = (
    "id, user_id, resume_id, document_id, status, stage, jd_text, context_text, requirements,"
    " claim_map, cards, answers, coverage, gap_note, error, cost_usd, created_at, finished_at"
)
_UPDATABLE = frozenset({
    "document_id", "status", "stage", "requirements", "claim_map", "cards", "answers",
    "coverage", "gap_note", "error", "cost_usd", "finished_at",
})  # fmt: skip
_JSON = frozenset(
    {"requirements", "claim_map", "cards", "answers", "coverage", "gap_note", "error"}
)


@dataclass(frozen=True)
class Run:
    id: UUID
    user_id: UUID
    resume_id: UUID
    document_id: UUID | None
    status: str
    stage: str | None
    jd_text: str
    context_text: str | None
    requirements: Any
    claim_map: Any
    cards: Any
    answers: Any
    coverage: Any
    gap_note: Any
    error: Any
    cost_usd: float
    created_at: datetime
    finished_at: datetime | None


async def create_run(
    conn: AsyncConnection, *, user_id: UUID, run_id: UUID, resume_id: UUID, jd_text: str,
    context_text: str | None,
) -> None:  # fmt: skip
    await conn.execute(
        "insert into tailor_runs (id, user_id, resume_id, status, jd_text, context_text)"
        " values (%s, %s, %s, 'queued', %s, %s)",
        (run_id, user_id, resume_id, jd_text, context_text),
    )


async def get_run(conn: AsyncConnection, user_id: UUID, run_id: UUID) -> Run | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"select {_RUN_COLUMNS} from tailor_runs where id = %s and user_id = %s",  # noqa: S608
            (run_id, user_id),
        )
        row = await cur.fetchone()
    return Run(**{**row, "cost_usd": float(row["cost_usd"])}) if row else None


async def update_run(
    conn: AsyncConnection, user_id: UUID, run_id: UUID, *,
    from_status: tuple[str, ...] | None = None, **fields: Any,
) -> bool:  # fmt: skip
    """Update columns of a run (only the whitelisted ones). With `from_status`, only if the run is
    in one of those statuses, so a double click or a late job changes nothing. False if no row."""
    if not fields or set(fields) - _UPDATABLE:
        raise ValueError(f"cannot update {sorted(set(fields) - _UPDATABLE) or 'nothing'}")
    sets = ", ".join(f"{k} = %s" for k in fields)
    values = [Jsonb(v) if k in _JSON and v is not None else v for k, v in fields.items()]
    where = "id = %s and user_id = %s"
    args: list[Any] = [*values, run_id, user_id]
    if from_status is not None:
        where += " and status = any(%s)"
        args.append(list(from_status))
    cur = await conn.execute(f"update tailor_runs set {sets} where {where}", args)  # noqa: S608
    return cur.rowcount == 1


# ---------------------------------------------------------------------------- quota


async def charge_quota(conn: AsyncConnection, user_id: UUID, limit: int) -> bool:
    """One tailor run against today's quota, atomically (API.md). False when the limit is used."""
    row = await (
        await conn.execute(
            "insert into usage_daily (user_id, day, tailor_runs) values (%s, current_date, 1)"
            " on conflict (user_id, day) do update set tailor_runs = usage_daily.tailor_runs + 1"
            " where usage_daily.tailor_runs < %s returning tailor_runs",
            (user_id, limit),
        )
    ).fetchone()
    return row is not None


async def refund_quota(conn: AsyncConnection, user_id: UUID) -> None:
    await conn.execute(
        "update usage_daily set tailor_runs = greatest(tailor_runs - 1, 0)"
        " where user_id = %s and day = current_date",
        (user_id,),
    )


# ---------------------------------------------------------------------------- facts

_FACT_COLUMNS = (
    "id, kind, text, source, node_id, span_start, span_end, answer_id, skills, numbers, period"
)


def _fact_row(row: dict[str, Any]) -> dict[str, Any]:
    span = (row["span_start"], row["span_end"]) if row["span_start"] is not None else None
    return {
        "id": row["id"], "kind": row["kind"], "text": row["text"], "source": row["source"],
        "node_id": row["node_id"], "span": span,
        "answer_id": str(row["answer_id"]) if row["answer_id"] else None,
        "skills": row["skills"], "numbers": row["numbers"], "period": row["period"],
    }  # fmt: skip


async def list_facts(
    conn: AsyncConnection, user_id: UUID, resume_id: UUID, run_id: UUID | None
) -> list[dict[str, Any]]:
    """The resume's own facts (`run_id` None) or one run's facts (context and answers), as plain
    dicts the caller validates into `Fact`."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"select {_FACT_COLUMNS} from facts where user_id = %s and resume_id = %s"  # noqa: S608
            " and run_id is not distinct from %s order by id",
            (user_id, resume_id, run_id),
        )
        return [_fact_row(r) for r in await cur.fetchall()]


async def replace_facts(
    conn: AsyncConnection, user_id: UUID, resume_id: UUID, run_id: UUID | None,
    facts: list[dict[str, Any]],
) -> None:  # fmt: skip
    """Store facts: the resume's (`run_id` None) replace the old ones; a run's are added."""
    if run_id is None:
        await conn.execute(
            "delete from facts where user_id = %s and resume_id = %s and run_id is null",
            (user_id, resume_id),
        )
    for f in facts:
        span = f.get("span")
        await conn.execute(
            "insert into facts (resume_id, id, user_id, run_id, source, kind, text, node_id,"
            " span_start, span_end, answer_id, skills, numbers, period)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " on conflict (resume_id, id) do nothing",
            (resume_id, f["id"], user_id, run_id, f["source"], f["kind"], f["text"],
             f.get("node_id"), span[0] if span else None, span[1] if span else None,
             UUID(f["answer_id"]) if f.get("answer_id") else None,
             f.get("skills", []), f.get("numbers", []), f.get("period")),
        )  # fmt: skip


# ---------------------------------------------------------------------------- saved answers


async def list_answers(conn: AsyncConnection, user_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "select id, key, question, value, run_id, created_at from saved_answers"
            " where user_id = %s order by created_at",
            (user_id,),
        )
        return list(await cur.fetchall())


async def upsert_answer(
    conn: AsyncConnection, *, user_id: UUID, key: str, question: str, value: Any,
    run_id: UUID | None,
) -> UUID:  # fmt: skip
    row = await (
        await conn.execute(
            "insert into saved_answers (user_id, key, question, value, run_id)"
            " values (%s, %s, %s, %s, %s)"
            " on conflict (user_id, key) do update set question = excluded.question,"
            " value = excluded.value, run_id = excluded.run_id, updated_at = now() returning id",
            (user_id, key, question, Jsonb(value), run_id),
        )
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


async def update_answer(conn: AsyncConnection, user_id: UUID, answer_id: UUID, value: Any) -> bool:
    cur = await conn.execute(
        "update saved_answers set value = %s, updated_at = now() where id = %s and user_id = %s",
        (Jsonb(value), answer_id, user_id),
    )
    return cur.rowcount == 1


async def delete_answer(conn: AsyncConnection, user_id: UUID, answer_id: UUID) -> bool:
    cur = await conn.execute(
        "delete from saved_answers where id = %s and user_id = %s", (answer_id, user_id)
    )
    return cur.rowcount == 1

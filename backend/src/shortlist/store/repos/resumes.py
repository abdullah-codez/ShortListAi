"""Resumes (docs/DATA_MODEL.md). Every query takes `user_id` and filters by it; another user's
resume reads as missing (SECURITY.md → Access control)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class Resume:
    id: UUID
    user_id: UUID
    filename: str
    sha256: str
    storage_path: str
    status: str
    tier: str | None
    adapter: str | None
    page_count: int | None
    base_document_id: UUID | None
    error: Any
    score: Any
    fonts_substituted: Any
    created_at: datetime


_COLUMNS = (
    "id, user_id, filename, sha256, storage_path, status, tier, adapter, page_count, "
    "base_document_id, error, score, fonts_substituted, created_at"
)


async def create(
    conn: AsyncConnection, *, user_id: UUID, resume_id: UUID, filename: str, sha256: str,
    storage_path: str,
) -> None:  # fmt: skip
    await conn.execute(
        "insert into resumes (id, user_id, filename, sha256, storage_path, status)"
        " values (%s, %s, %s, %s, %s, 'ingesting')",
        (resume_id, user_id, filename, sha256, storage_path),
    )


async def get(conn: AsyncConnection, user_id: UUID, resume_id: UUID) -> Resume | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"select {_COLUMNS} from resumes where id = %s and user_id = %s",  # noqa: S608
            (resume_id, user_id),
        )
        row = await cur.fetchone()
    return Resume(**row) if row else None


async def list_for(conn: AsyncConnection, user_id: UUID) -> list[Resume]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"select {_COLUMNS} from resumes where user_id = %s order by created_at desc",  # noqa: S608
            (user_id,),
        )
        return [Resume(**row) for row in await cur.fetchall()]


async def uploads_since(conn: AsyncConnection, user_id: UUID, window: timedelta) -> int:
    row = await (
        await conn.execute(
            "select count(*) from resumes where user_id = %s and created_at > now() - %s",
            (user_id, window),
        )
    ).fetchone()
    return int(row[0]) if row else 0


async def finish_ingest(
    conn: AsyncConnection, *, user_id: UUID, resume_id: UUID, status: str, tier: str | None,
    adapter: str | None, page_count: int | None, base_document_id: UUID | None,
    error: dict[str, Any] | None, review: dict[str, Any] | None = None,
    fonts_substituted: list[Any] | None = None,
) -> None:  # fmt: skip
    """`review` goes to `score` (what the review screen needs: page counts, reasons, missing
    lines); `fonts_substituted` lists the fonts the replica draws differently."""
    await conn.execute(
        "update resumes set status = %s, tier = %s, adapter = %s, page_count = %s,"
        " base_document_id = %s, error = %s, score = %s, fonts_substituted = %s"
        " where id = %s and user_id = %s",
        (status, tier, adapter, page_count, base_document_id,
         Jsonb(error) if error is not None else None,
         Jsonb(review) if review is not None else None,
         Jsonb(fonts_substituted if fonts_substituted is not None else []),  # not null
         resume_id, user_id),
    )  # fmt: skip


async def set_status(
    conn: AsyncConnection, *, user_id: UUID, resume_id: UUID, from_status: str, status: str,
    adapter: str | None = None,
) -> bool:  # fmt: skip
    """Move a resume from one status to another (the review actions). False if it wasn't in
    `from_status`, so a double click or a stale screen changes nothing."""
    row = await (
        await conn.execute(
            "update resumes set status = %s, adapter = coalesce(%s, adapter)"
            " where id = %s and user_id = %s and status = %s returning id",
            (status, adapter, resume_id, user_id, from_status),
        )
    ).fetchone()
    return row is not None

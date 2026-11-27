"""`run_events` rows: the ordered event stream the WebSocket replays (docs/API.md → WebSocket)."""

from typing import Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb
from pydantic import JsonValue

EventType = Literal["stage", "cards", "compiled", "failed", "done"]


async def add_event(
    conn: AsyncConnection,
    *,
    user_id: UUID,
    type: EventType,
    payload: JsonValue,
    run_id: UUID | None = None,
    document_id: UUID | None = None,
) -> int:
    """Append an event and wake WebSocket listeners on `run_events`. Returns its `seq`."""
    row = await (
        await conn.execute(
            """
            insert into run_events (user_id, run_id, document_id, type, payload)
            values (%s, %s, %s, %s, %s) returning seq
            """,
            (user_id, run_id, document_id, type, Jsonb(payload)),
        )
    ).fetchone()
    assert row is not None
    await conn.execute("select pg_notify('run_events', %s)", (str(row[0]),))
    return int(row[0])


async def events_for_document(
    conn: AsyncConnection, user_id: UUID, document_id: UUID, after_seq: int = 0
) -> list[tuple[int, str, JsonValue]]:
    """(seq, type, payload) for one user's document, oldest first."""
    rows = await (
        await conn.execute(
            """
            select seq, type, payload from run_events
            where user_id = %s and document_id = %s and seq > %s order by seq
            """,
            (user_id, document_id, after_seq),
        )
    ).fetchall()
    return [(int(r[0]), str(r[1]), r[2]) for r in rows]

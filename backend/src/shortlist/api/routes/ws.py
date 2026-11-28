"""`GET /v1/ws?token=<JWT>` (API.md → WebSocket).

The client subscribes to documents or runs, optionally `after_seq`, and gets their run events
in `seq` order, replayed first. A ping goes out every 20 s. Every send goes through `safe_send`:
a failed send closes the socket and ends the loop, so a dead socket is never kept (v1 bug S8),
and a client that connects after a failure still gets the failure event with its message.
"""

import asyncio
import contextlib
import time
from typing import Any
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from shortlist.api.auth import settings_dep, user_from_token
from shortlist.api.deps import make_storage
from shortlist.api.errors import ApiError
from shortlist.logs import get_logger
from shortlist.store.storage import Storage

router = APIRouter(tags=["ws"])
log = get_logger(__name__)
POLL_S = 0.5  # how often new events are looked for
PING_S = 20.0  # API.md
CLOSE_UNAUTHENTICATED = 4401


async def safe_send(ws: WebSocket, message: dict[str, Any]) -> bool:
    """Send, or report the socket dead. Never raises (v1 bug S8: errors were swallowed)."""
    try:
        await ws.send_json(message)
        return True
    except (WebSocketDisconnect, RuntimeError, OSError) as exc:
        log.info("ws.send_failed", error=type(exc).__name__)
        return False


async def _events(
    conn: AsyncConnection,
    user: UUID,
    docs: set[UUID],
    runs: set[UUID],
    after: int,
    storage: Storage,
) -> list[dict[str, Any]]:
    if not docs and not runs:
        return []
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """
            select seq, type, run_id, document_id, payload from run_events
            where user_id = %s and seq > %s
              and (document_id = any(%s) or run_id = any(%s))
            order by seq limit 200
            """,
            (user, after, list(docs), list(runs)),
        )
        rows = await cur.fetchall()
    out = []
    for row in rows:
        event = {"seq": row["seq"], "type": row["type"], **(row["payload"] or {})}
        if row["document_id"]:
            event["document_id"] = str(row["document_id"])
        if row["run_id"]:
            event["run_id"] = str(row["run_id"])
        if isinstance(event.get("pdf_path"), str):  # API.md: compiled events carry a signed URL
            event["pdf_url"] = await asyncio.to_thread(storage.signed_url, "outputs",
                                                       event["pdf_path"])  # fmt: skip
        out.append(event)
    return out


@router.websocket("/v1/ws")
async def websocket(ws: WebSocket, token: str = "") -> None:
    settings = settings_dep(ws)  # type: ignore[arg-type]
    try:
        user = user_from_token(token, settings)
    except ApiError:
        await ws.close(code=CLOSE_UNAUTHENTICATED)
        return
    storage: Storage | None = getattr(ws.app.state, "storage", None)
    if storage is None:
        storage = ws.app.state.storage = make_storage(settings)
    await ws.accept()
    docs: set[UUID] = set()
    runs: set[UUID] = set()
    after = 0
    last_ping = time.monotonic()
    conn = await AsyncConnection.connect(settings.require_database_url(), autocommit=True)
    try:
        while True:
            with contextlib.suppress(TimeoutError):
                message = await asyncio.wait_for(ws.receive_json(), timeout=POLL_S)
                if isinstance(message, dict) and message.get("type") == "subscribe":
                    for key, into in (("document_id", docs), ("run_id", runs)):
                        if key in message:
                            into.add(UUID(str(message[key])))
                    if "after_seq" in message:  # replay from here (API.md: resubscribe with seq)
                        after = int(message["after_seq"])
            for event in await _events(conn, user, docs, runs, after, storage):
                if not await safe_send(ws, event):
                    return
                after = max(after, int(event["seq"]))
            if time.monotonic() - last_ping >= PING_S:
                if not await safe_send(ws, {"type": "ping"}):
                    return
                last_ping = time.monotonic()
    except (WebSocketDisconnect, ValueError):
        return
    finally:
        await conn.close()

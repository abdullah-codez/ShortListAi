"""`GET /v1/ws?token=<JWT>` (API.md → WebSocket).

The client subscribes to documents or runs, each with its own `after_seq`, and gets their run
events in `seq` order, replayed first. A ping goes out every 20 s. Every send goes through
`safe_send`: a failed send ends the loop and closes the database connection, so a dead socket is
never kept (v1 bug S8), and a client that connects after a failure still gets the failure event.

`seq` comes from a sequence, so a transaction that took a lower `seq` can commit after a higher
one was already sent. Each poll therefore also looks back over the last `LOOKBACK_S` seconds of
events and skips the ones already sent; a transaction that writes an event commits well within
that window (D-61).
"""

import asyncio
import contextlib
import json
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from shortlist.api.auth import settings_dep, token_claims
from shortlist.api.errors import ApiError
from shortlist.logs import get_logger
from shortlist.store.storage import Storage, make_storage

router = APIRouter(tags=["ws"])
log = get_logger(__name__)
POLL_S = 0.5  # how often new events are looked for
PING_S = 20.0  # API.md
LOOKBACK_S = 30  # late commits with a lower seq are still delivered (module docstring)
MAX_SUBSCRIPTIONS = 20
CLOSE_UNAUTHENTICATED = 4401


async def safe_send(ws: WebSocket, message: dict[str, Any]) -> bool:
    """Send, or report the socket dead. Never raises (v1 bug S8: errors were swallowed)."""
    try:
        await ws.send_json(message)
        return True
    except (WebSocketDisconnect, RuntimeError, OSError) as exc:
        log.info("ws.send_failed", error=type(exc).__name__)
        return False


@dataclass
class Subscription:
    column: str  # "document_id" | "run_id"
    id: UUID
    after: int
    floor: int = 0  # the client's after_seq: it has everything up to here
    sent: set[int] = field(default_factory=set)  # seqs sent from the look-back window


async def _events(
    conn: AsyncConnection, user: UUID, sub: Subscription, storage: Storage
) -> list[dict[str, Any]]:
    """The subscription's unsent events, in seq order (owner only: `user_id` is filtered)."""
    column = "document_id" if sub.column == "document_id" else "run_id"
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"""
            select seq, type, run_id, document_id, payload from run_events
            where user_id = %s and {column} = %s
              and (seq > %s or created_at > now() - make_interval(secs => %s))
            order by seq limit 200
            """,  # noqa: S608 - column is one of two literals
            (user, sub.id, sub.after, LOOKBACK_S),
        )
        rows = await cur.fetchall()
    out = []
    for row in rows:
        if row["seq"] in sub.sent or row["seq"] <= sub.floor:
            continue
        event = {"seq": row["seq"], "type": row["type"], **(row["payload"] or {})}
        if row["document_id"]:
            event["document_id"] = str(row["document_id"])
        if row["run_id"]:
            event["run_id"] = str(row["run_id"])
        if isinstance(event.get("pdf_path"), str):  # API.md: compiled events carry a signed URL
            event["pdf_url"] = await asyncio.to_thread(
                storage.signed_url, "outputs", event["pdf_path"]
            )
        out.append(event)
    return out


def _subscription(message: Any) -> Subscription:
    """Parse a subscribe message; ValueError/TypeError/KeyError when it is malformed."""
    if not isinstance(message, dict) or message.get("type") != "subscribe":
        raise ValueError("expected {type: subscribe}")
    keys = [k for k in ("document_id", "run_id") if k in message]
    if len(keys) != 1:
        raise ValueError("subscribe to one document_id or run_id")
    after = message.get("after_seq", 0)
    if not isinstance(after, int) or isinstance(after, bool) or after < 0:
        raise ValueError("after_seq must be a non-negative integer")
    return Subscription(keys[0], UUID(str(message[keys[0]])), after, floor=after)


@router.websocket("/v1/ws")
async def websocket(ws: WebSocket, token: str = "") -> None:
    settings = settings_dep(ws)  # type: ignore[arg-type]
    await ws.accept()  # accept first: a close before accept reaches the browser as 1006, not 4401
    try:
        user, expires = token_claims(token, settings)
    except ApiError:
        await ws.close(code=CLOSE_UNAUTHENTICATED)
        return
    storage: Storage | None = getattr(ws.app.state, "storage", None)
    if storage is None:
        storage = ws.app.state.storage = make_storage(settings)
    subs: dict[tuple[str, UUID], Subscription] = {}
    last_ping = time.monotonic()
    conn = await AsyncConnection.connect(settings.require_database_url(), autocommit=True)
    try:
        while True:
            if time.time() >= expires:  # the token ran out: the client reconnects with a new one
                await ws.close(code=CLOSE_UNAUTHENTICATED)
                return
            frame: Any = None
            with contextlib.suppress(TimeoutError):
                frame = await asyncio.wait_for(ws.receive(), timeout=POLL_S)
            if frame is not None and frame["type"] == "websocket.disconnect":
                return
            if frame is not None:
                try:  # a non-JSON or binary frame gets an error frame too (API.md)
                    sub = _subscription(json.loads(frame.get("text") or "null"))
                except (ValueError, TypeError, KeyError) as exc:
                    error = {"code": "invalid_input", "message": str(exc)}
                    if not await safe_send(ws, {"type": "error", "error": error}):
                        return
                else:
                    if len(subs) >= MAX_SUBSCRIPTIONS and (sub.column, sub.id) not in subs:
                        error = {"code": "invalid_input", "message": "too many subscriptions"}
                        if not await safe_send(ws, {"type": "error", "error": error}):
                            return
                    else:
                        subs[(sub.column, sub.id)] = sub  # a resubscribe replays from its seq
            for sub in subs.values():
                for event in await _events(conn, user, sub, storage):
                    if not await safe_send(ws, event):
                        return
                    sub.sent.add(int(event["seq"]))
                    sub.after = max(sub.after, int(event["seq"]))
                if len(sub.sent) > 1000:  # keep only what the look-back window can return again
                    sub.sent = set(sorted(sub.sent)[-500:])
                    sub.floor = max(sub.floor, min(sub.sent) - 1)
            if time.monotonic() - last_ping >= PING_S:
                if not await safe_send(ws, {"type": "ping"}):
                    return
                last_ping = time.monotonic()
    except WebSocketDisconnect:
        return
    finally:
        await conn.close()

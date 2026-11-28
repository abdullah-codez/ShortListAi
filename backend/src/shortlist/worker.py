"""Job worker entry point: runs ingest (M1-T10) and, from M3-T6, the tailor graph
(docs/ARCHITECTURE.md, TAILORING_PIPELINE.md).

Ingest in M1 is replica only, Tier A Jake's (ROADMAP M1-T10): read the upload into a PageModel,
tier it (REPLICA_ENGINE.md §2), extract a Jake's PDF into a base document (version 0), and queue
its first compile. Tier B (the generic adapter) arrives in M2, so other PDFs end `unsupported`
with the reason; nothing is guessed (invariant 6). Events go to the resume's run
(`run_id = resume_id`, the id POST /resumes returns).
"""

import argparse
import asyncio
import contextlib
import os
import signal
import socket
from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import AsyncConnection
from pydantic import BaseModel, ConfigDict, ValidationError

from shortlist.adapters.jakes.extract import NotJakes
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.api.deps import make_storage
from shortlist.api.services import queue_compile
from shortlist.config import ConfigError, Settings, get_settings
from shortlist.docmodel.models import DocumentVersion
from shortlist.logs import configure_logging, get_logger
from shortlist.replica.pdfread import PageModel, UnreadablePdf, read_pdf
from shortlist.store import jobs
from shortlist.store.events import add_event
from shortlist.store.repos import documents, resumes
from shortlist.store.storage import Storage

HANDLED_KINDS: tuple[str, ...] = ("ingest",)
TIER_A_MIN = 0.80  # REPLICA_ENGINE.md §2
SCANNED_CHARS = 200  # fewer text characters on page 1: scanned (tier C)
MAX_TIER_AB_PAGES = 2  # more pages: tier C
IDLE_WAIT_S = 5.0
log = get_logger(__name__)
JAKES = JakesAdapter()


class IngestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: UUID
    resume_id: UUID


def tier_of(model: PageModel) -> tuple[str, str | None]:
    """(tier, reason) by REPLICA_ENGINE.md §2, for the parts M1 needs."""
    first = model.pages[0] if model.pages else None
    if first is None or sum(len(c.text.strip()) for c in first.chars) < SCANNED_CHARS:
        return "C", "scanned or no text"
    if model.meta.pages > MAX_TIER_AB_PAGES:
        return "C", f"{model.meta.pages} pages (Tier A and B handle at most {MAX_TIER_AB_PAGES})"
    if any(p.rotated_glyphs or p.unreadable_glyphs for p in model.pages):
        return "C", "rotated or unreadable glyphs"
    if JAKES.fingerprint(model) >= TIER_A_MIN:
        return "A", None
    return "B", "not a supported template yet (the generic adapter arrives in M2)"


async def ingest(conn: AsyncConnection, payload: IngestPayload, storage: Storage) -> None:
    resume = await resumes.get(conn, payload.user_id, payload.resume_id)
    if resume is None:
        return  # deleted meanwhile
    run = payload.resume_id
    data = await asyncio.to_thread(storage.get, "uploads", resume.storage_path)
    try:
        model = await asyncio.to_thread(read_pdf, data)
    except UnreadablePdf as exc:
        await _finish(conn, payload, "failed", None, None, {"code": "replica_unsupported",
                                                           "message": str(exc)})  # fmt: skip
        return
    tier, reason = tier_of(model)
    document_id: UUID | None = None
    if tier == "A":
        try:
            tree, style = await asyncio.to_thread(JAKES.extract, model)
        except NotJakes as exc:
            tier, reason = "B", f"close to Jake's template but not exact ({exc})"
        else:
            document_id = uuid4()
            version = DocumentVersion(
                document_id=document_id, resume_id=payload.resume_id, kind="base", version=0,
                parent_version=None, tree=tree, style=style, created_by="ingest",
            )  # fmt: skip
            async with conn.transaction():
                await documents.create(conn, user_id=payload.user_id, document_id=document_id,
                                       resume_id=payload.resume_id, kind="base")  # fmt: skip
                await documents.add_version(conn, payload.user_id, version)
                await queue_compile(conn, payload.user_id, version)
    status = "ready" if document_id else "unsupported"
    error = None if document_id else {"code": "replica_unsupported", "message": reason or ""}
    await _finish(conn, payload, status, tier, document_id, error, pages=model.meta.pages)
    log.info("ingest.done", resume_id=str(run), tier=tier, status=status)


async def _finish(
    conn: AsyncConnection, payload: IngestPayload, status: str, tier: str | None,
    document_id: UUID | None, error: dict[str, Any] | None, *, pages: int | None = None,
) -> None:  # fmt: skip
    async with conn.transaction():
        await resumes.finish_ingest(
            conn, user_id=payload.user_id, resume_id=payload.resume_id, status=status, tier=tier,
            adapter="jakes" if document_id else None, page_count=pages,
            base_document_id=document_id, error=error,
        )  # fmt: skip
        event: dict[str, Any] = {
            "status": status,
            "tier": tier,
            "document_id": str(document_id) if document_id else None,
        }
        if error:
            event["error"] = error
        await add_event(conn, user_id=payload.user_id, type="done" if document_id else "failed",
                        run_id=payload.resume_id, payload=event)  # fmt: skip


async def run_once(conn: AsyncConnection, *, worker: str, storage: Storage) -> bool:
    """Process one ingest job if there is one. Returns whether a job was taken."""
    async with conn.transaction():
        job = await jobs.claim(conn, "ingest", worker)
    if job is None:
        return False
    try:
        payload = IngestPayload.model_validate(job.payload)
    except ValidationError:
        async with conn.transaction():
            await jobs.fail(conn, job, "invalid_payload", retry=False)
        return True
    try:
        await ingest(conn, payload, storage)
    except Exception as exc:  # noqa: BLE001 - ours: retry, then report; never crash the loop
        async with conn.transaction():
            status = await jobs.fail(conn, job, f"transient:{type(exc).__name__}", retry=True)
        if status == "failed":
            error = {"code": "internal", "message": "the upload couldn't be read"}
            await _finish(conn, payload, "failed", None, None, error)
        log.warning("ingest.retry", error=type(exc).__name__, status=status)
        return True
    async with conn.transaction():
        await jobs.complete(conn, job)
    return True


async def serve(settings: Settings, *, once: bool = False) -> None:
    worker = f"ingest@{socket.gethostname()}:{os.getpid()}"
    storage = make_storage(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
            loop.add_signal_handler(sig, stop.set)
    async with await AsyncConnection.connect(
        settings.require_database_url(), autocommit=True
    ) as conn:
        await conn.execute(f"listen {jobs.channel('ingest')}")
        while not stop.is_set():
            if await run_once(conn, worker=worker, storage=storage):
                continue
            if once:
                return
            async for _ in conn.notifies(timeout=IDLE_WAIT_S, stop_after=1):
                pass


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ShortListAI job worker (ingest).")
    parser.add_argument("--once", action="store_true", help="drain the queue, then exit")
    args = parser.parse_args(argv)
    configure_logging()
    try:
        asyncio.run(serve(get_settings(), once=args.once), loop_factory=asyncio.SelectorEventLoop)
    except ConfigError as exc:
        log.error("worker.config", error=str(exc))
        return 1
    except psycopg.OperationalError:
        log.error("worker.db_unreachable")
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

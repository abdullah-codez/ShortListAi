"""Job worker entry point: runs ingest (M1-T10) and, from M3-T6, the tailor graph
(docs/ARCHITECTURE.md, TAILORING_PIPELINE.md).

Ingest in M1 is replica only, Tier A Jake's (ROADMAP M1-T10): read the upload into a PageModel,
tier it (`replica/tiering.py`, REPLICA_ENGINE.md §2), extract a Jake's PDF into a base document
(version 0), and queue its first compile. Tier B (the generic adapter) arrives in M2, so other
PDFs end `unsupported` with the reason; nothing is guessed (invariant 6). Events go to the
resume's run (`run_id = resume_id`, the id POST /resumes returns).
"""

import argparse
import asyncio
import contextlib
import os
import signal
import socket
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import AsyncConnection
from pydantic import BaseModel, ConfigDict, ValidationError

from shortlist import rendering
from shortlist.adapters.base import UnsupportedStyle
from shortlist.adapters.jakes.extract import NotJakes
from shortlist.config import ConfigError, Settings, get_settings
from shortlist.docmodel.models import DocumentVersion
from shortlist.logs import configure_logging, get_logger
from shortlist.replica.pdfread import UnreadablePdf, read_pdf
from shortlist.replica.tiering import tier_of
from shortlist.store import jobs
from shortlist.store.events import add_event
from shortlist.store.jobs import Job
from shortlist.store.repos import documents, resumes
from shortlist.store.storage import Storage, make_storage

HANDLED_KINDS: tuple[str, ...] = ("ingest",)
IDLE_WAIT_S = 5.0
log = get_logger(__name__)
TIER_A = (rendering.ADAPTERS["jakes"],)  # Tier A adapters, by index in TierResult.adapter


class IngestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: UUID
    resume_id: UUID


@dataclass(frozen=True)
class Outcome:
    status: str  # resumes.status
    tier: str | None
    pages: int | None
    error: dict[str, Any] | None
    version: DocumentVersion | None = None


def _unsupported(tier: str | None, reason: str, pages: int | None) -> Outcome:
    return Outcome("unsupported", tier, pages, {"code": "replica_unsupported", "message": reason})


def assess(data: bytes, resume_id: UUID) -> Outcome:
    """Read, tier and (Tier A) extract. Pure: no database, so a retry recomputes the same."""
    try:
        model = read_pdf(data)
    except UnreadablePdf as exc:
        return Outcome("failed", None, None, {"code": "replica_unsupported", "message": str(exc)})
    pages = model.meta.pages
    result = tier_of(model, TIER_A)
    if result.tier != "A" or result.adapter is None:
        return _unsupported(result.tier, result.reason or "", pages)
    adapter = TIER_A[result.adapter]
    try:
        tree, style = adapter.extract(model)
    except NotJakes as exc:
        return _unsupported("B", f"it is close to Jake's template but not exact ({exc})", pages)
    version = DocumentVersion(
        document_id=uuid4(), resume_id=resume_id, kind="base", version=0, parent_version=None,
        tree=tree, style=style, created_by="ingest",
    )  # fmt: skip
    return Outcome("ready", "A", pages, None, version)


async def _record(conn: AsyncConnection, job: Job, payload: IngestPayload, out: Outcome) -> bool:
    """Everything an ingest writes, in one transaction with the job's completion (a retry after a
    crash finds the resume still `ingesting` and nothing half-written). False if the lock was lost.
    """
    try:
        async with conn.transaction():
            document_id: UUID | None = None
            if out.version is not None:
                try:
                    async with conn.transaction():  # savepoint: an unrenderable style undoes it
                        await documents.create(
                            conn, user_id=payload.user_id, document_id=out.version.document_id,
                            resume_id=payload.resume_id, kind="base",
                        )  # fmt: skip
                        await documents.add_version(conn, payload.user_id, out.version)
                        await rendering.queue_compile(conn, payload.user_id, out.version)
                    document_id = out.version.document_id
                except UnsupportedStyle as exc:  # deterministic: retrying can't help
                    out = _unsupported("A", f"its style can't be reproduced yet ({exc})", out.pages)
            await _write_status(conn, payload, out, document_id)
            if not await jobs.complete(conn, job):
                raise psycopg.Rollback
            return True
    except psycopg.Rollback:
        return False
    return False


async def _write_status(
    conn: AsyncConnection, payload: IngestPayload, out: Outcome, document_id: UUID | None
) -> None:
    await resumes.finish_ingest(
        conn, user_id=payload.user_id, resume_id=payload.resume_id, status=out.status,
        tier=out.tier, adapter="jakes" if document_id else None, page_count=out.pages,
        base_document_id=document_id, error=out.error,
    )  # fmt: skip
    event: dict[str, Any] = {"status": out.status, "tier": out.tier,
                             "document_id": str(document_id) if document_id else None}  # fmt: skip
    if out.error:
        event["error"] = out.error
    await add_event(conn, user_id=payload.user_id, type="done" if document_id else "failed",
                    run_id=payload.resume_id, payload=event)  # fmt: skip


async def _reap(conn: AsyncConnection) -> None:
    """A job whose worker died on its last attempt fails loudly instead of hanging (invariant 6)."""
    async with conn.transaction():
        for job in await jobs.reap_stale(conn, "ingest"):
            try:
                payload = IngestPayload.model_validate(job.payload)
            except ValidationError:
                continue
            resume = await resumes.get(conn, payload.user_id, payload.resume_id)
            if resume is not None and resume.status == "ingesting":
                error = {
                    "code": "internal",
                    "message": "reading the upload didn't finish; upload it again",
                }
                await _write_status(conn, payload, Outcome("failed", None, None, error), None)
            log.warning("ingest.stale_exhausted", job_id=job.id)


async def run_once(conn: AsyncConnection, *, worker: str, storage: Storage) -> bool:
    """Process one ingest job if there is one. Returns whether a job was taken."""
    await _reap(conn)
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
    resume = await resumes.get(conn, payload.user_id, payload.resume_id)
    if resume is None or resume.status != "ingesting":  # deleted, or already ingested
        async with conn.transaction():
            await jobs.complete(conn, job)
        return True
    try:
        data = await asyncio.to_thread(storage.get, "uploads", resume.storage_path)
        out = await asyncio.to_thread(assess, data, payload.resume_id)
        recorded = await _record(conn, job, payload, out)
    except Exception as exc:  # noqa: BLE001 - ours: retry, then report; never crash the loop
        async with conn.transaction():
            status = await jobs.fail(conn, job, f"transient:{type(exc).__name__}", retry=True)
            if status == "failed":
                error = {"code": "internal", "message": "the upload couldn't be processed"}
                await _write_status(conn, payload, Outcome("failed", None, None, error), None)
        log.warning("ingest.retry", error=type(exc).__name__, status=status)
        return True
    log.info("ingest.done", resume_id=str(payload.resume_id), tier=out.tier, status=out.status,
             lost=not recorded)  # fmt: skip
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

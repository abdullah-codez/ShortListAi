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
import shutil
import signal
import socket
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import AsyncConnection
from pydantic import BaseModel, ConfigDict, ValidationError

from shortlist import rendering
from shortlist.adapters.base import UnsupportedStyle
from shortlist.adapters.jakes.extract import NotJakes
from shortlist.compile.pages import page_count, png_bytes, render_pages
from shortlist.compile.sandbox import harden
from shortlist.compile.scan import scan
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import CompileFailed, FailureKind, compile_tex
from shortlist.config import ConfigError, Settings, compile_env, get_settings
from shortlist.docmodel.models import ContentTree, DocumentVersion, StyleSpec
from shortlist.llm.port import ModelPort
from shortlist.logs import configure_logging, get_logger
from shortlist.replica.build import build_tier_b
from shortlist.replica.pdfread import UnreadablePdf, read_pdf
from shortlist.replica.tiering import tier_of
from shortlist.store import jobs
from shortlist.store.events import add_event
from shortlist.store.jobs import Job, JobKind
from shortlist.store.repos import documents, resumes
from shortlist.store.storage import Storage, make_storage, review_page_path
from shortlist.tailor import runner as tailor_runner
from shortlist.tailor.fit import PageCounter

HANDLED_KINDS: tuple[JobKind, ...] = ("ingest", "tailor", "resume_cards")
IDLE_WAIT_S = 5.0
COUNT_TIMEOUT_S = 60.0  # one compile while fitting a tailored document to its page limit
log = get_logger(__name__)
TIER_A = (rendering.JAKES,)  # Tier A adapters, by index in TierResult.adapter


class IngestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: UUID
    resume_id: UUID


ORIGINAL_DPI = 100  # the review screen's picture of the upload
MAX_MISSING_LINES = 50  # lines listed on the review screen


@dataclass(frozen=True)
class Outcome:
    status: str  # resumes.status
    tier: str | None
    pages: int | None
    error: dict[str, Any] | None
    version: DocumentVersion | None = None
    adapter: str | None = None  # the adapter of `version`
    review: dict[str, Any] | None = None  # what the review screen needs (resumes.score)
    fonts: list[Any] | None = None  # fonts drawn differently (resumes.fonts_substituted)
    originals: tuple[bytes, ...] = ()  # PNG pages of the upload, for the review screen


def _unsupported(tier: str | None, reason: str, pages: int | None) -> Outcome:
    return Outcome("unsupported", tier, pages, {"code": "replica_unsupported", "message": reason})


def assess(data: bytes, resume_id: UUID, settings: Settings) -> Outcome:
    """Read, tier and extract: Tier A by the template's geometry, otherwise Tier B (a generic
    replica, compiled here to check its page count). Pure: no database, so a retry recomputes the
    same."""
    try:
        model = read_pdf(data)
    except UnreadablePdf as exc:
        return Outcome("failed", None, None, {"code": "replica_unsupported", "message": str(exc)})
    pages = model.meta.pages
    result = tier_of(model, TIER_A)
    if result.tier == "C":
        return _unsupported("C", result.reason or "", pages)
    if result.tier == "A" and result.adapter is not None:
        try:
            tree, style = TIER_A[result.adapter].extract(model)
        except NotJakes:
            pass  # close to Jake's but not exact: the generic replica reads it instead
        else:
            version = DocumentVersion(
                document_id=uuid4(), resume_id=resume_id, kind="base", version=0,
                parent_version=None, tree=tree, style=style, created_by="ingest",
            )  # fmt: skip
            if _compiles(version, settings):
                return Outcome("ready", "A", pages, None, version, adapter="jakes")
            # a character the font lacks stops the compile (D-53): never call that `ready`
    return _assess_tier_b(model, data, resume_id, settings)


def _compiles(version: DocumentVersion, settings: Settings) -> bool:
    adapter = rendering.adapter_for(version)
    try:
        tex = adapter.render(version.tree, version.style).tex
        compile_tex(
            tex, tectonic=settings.tectonic_bin, timeout_s=settings.compile_timeout_s,
            assets={**adapter.assets(version.style), **SUPPORT_ASSETS}, env=compile_env(),
            only_cached=settings.tectonic_only_cached,
        )  # fmt: skip
    except (CompileFailed, UnsupportedStyle):
        return False
    return True


def _assess_tier_b(model: Any, data: bytes, resume_id: UUID, settings: Settings) -> Outcome:
    adapter = rendering.GENERIC
    pages = model.meta.pages
    originals = tuple(png_bytes(img) for img in render_pages(data, ORIGINAL_DPI))

    def compile_pdf(tree: ContentTree, style: StyleSpec) -> bytes:
        tex = adapter.render(tree, style).tex
        if scan(tex):  # our own output, but the scan is the rule for everything we compile
            raise CompileFailed(FailureKind.FORBIDDEN_PRIMITIVE, "the replica failed the scan")
        return compile_tex(
            tex, tectonic=settings.tectonic_bin, timeout_s=settings.compile_timeout_s,
            assets={**adapter.assets(style), **SUPPORT_ASSETS}, env=compile_env(),
            only_cached=settings.tectonic_only_cached,
        ).pdf  # fmt: skip

    try:
        built = build_tier_b(model, compile_pdf=compile_pdf, pages_of=page_count)
    except (CompileFailed, UnsupportedStyle):  # never log the message: it can hold resume text
        error = {"code": "replica_failed", "message": "the replica couldn't be built"}
        reasons = [error["message"], "upload a different file, or a version saved as a PDF again"]
        return Outcome(
            "needs_review", "B", pages, error, originals=originals,
            review={"reasons": reasons, "original_pages": pages, "replica_pages": None,
                    "missing_lines": [], "can_accept": False},
        )  # fmt: skip
    review = {
        "original_pages": built.original_pages, "replica_pages": built.replica_pages,
        "reasons": built.reasons, "notes": built.notes, "can_accept": built.can_accept,
        "missing_lines": built.missing[:MAX_MISSING_LINES],
    }  # fmt: skip
    fonts = [s.model_dump(mode="json") for s in built.substitutions]
    version = None
    if built.can_accept and built.tree is not None and built.style is not None:
        version = DocumentVersion(
            document_id=uuid4(), resume_id=resume_id, kind="base", version=0,
            parent_version=None, tree=built.tree, style=built.style, created_by="ingest",
        )  # fmt: skip
    return Outcome(
        built.status, "B", pages, None, version, adapter="generic" if version else None,
        review=review, fonts=fonts, originals=originals,
    )  # fmt: skip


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
                    out = _unsupported(
                        out.tier, f"its style can't be reproduced yet ({exc})", out.pages
                    )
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
        tier=out.tier, adapter=out.adapter if document_id else None, page_count=out.pages,
        base_document_id=document_id, error=out.error, review=out.review,
        fonts_substituted=out.fonts,
    )  # fmt: skip
    event: dict[str, Any] = {"status": out.status, "tier": out.tier,
                             "document_id": str(document_id) if document_id else None}  # fmt: skip
    if out.error:
        event["error"] = out.error
    await add_event(conn, user_id=payload.user_id, type="done" if document_id else "failed",
                    run_id=payload.resume_id, payload=event)  # fmt: skip


def _store_originals(storage: Storage, payload: IngestPayload, out: Outcome) -> None:
    for n, png in enumerate(out.originals, start=1):
        storage.put("outputs", review_page_path(payload.user_id, payload.resume_id, n), png,
                    "image/png")  # fmt: skip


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


async def run_once(
    conn: AsyncConnection, *, worker: str, storage: Storage, settings: Settings,
    port: ModelPort | None = None, count: PageCounter | None = None,
) -> bool:  # fmt: skip
    """Process one job (ingest first, then tailor and card timeouts) if there is one. Returns
    whether a job was taken. `port` is the model; none means tailor jobs fail loudly."""
    await _reap(conn)
    async with conn.transaction():
        job = await jobs.claim(conn, "ingest", worker)
    if job is None:
        for kind in HANDLED_KINDS[1:]:
            async with conn.transaction():
                other = await jobs.claim(conn, kind, worker)
            if other is not None:
                await tailor_runner.handle_job(
                    conn, other, port or model_port(settings), count or page_counter(settings)
                )
                return True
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
        out = await asyncio.to_thread(assess, data, payload.resume_id, settings)
        await asyncio.to_thread(_store_originals, storage, payload, out)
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


def page_counter(settings: Settings) -> PageCounter | None:
    """Compile a version and count its pages (the fit step), or None when there is no Tectonic."""
    if shutil.which(settings.tectonic_bin) is None:
        return None

    async def count(version: DocumentVersion) -> int:
        adapter = rendering.adapter_for(version)
        tex = adapter.render(version.tree, version.style).tex
        assets = {**adapter.assets(version.style), **SUPPORT_ASSETS}
        out = await asyncio.to_thread(
            compile_tex, tex, tectonic=settings.tectonic_bin, timeout_s=COUNT_TIMEOUT_S,
            env=compile_env(), assets=assets, only_cached=settings.tectonic_only_cached,
        )  # fmt: skip
        return page_count(out.pdf)

    return count


def model_port(settings: Settings) -> ModelPort | None:
    """The DeepSeek port, or None when no key is set (tailor jobs then fail with a clear code)."""
    if settings.deepseek_api_key is None or not settings.deepseek_api_key.get_secret_value():
        return None
    from shortlist.llm.calls import db_recorder
    from shortlist.llm.deepseek import DeepSeekPort

    @contextlib.asynccontextmanager
    async def connect() -> AsyncIterator[AsyncConnection]:
        async with await AsyncConnection.connect(
            settings.require_database_url(), autocommit=True
        ) as conn:
            yield conn

    return DeepSeekPort(settings, record=db_recorder(connect))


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
        for kind in HANDLED_KINDS:
            await conn.execute(f"listen {jobs.channel(kind)}")
        while not stop.is_set():
            if await run_once(conn, worker=worker, storage=storage, settings=settings):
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
    # Tectonic runs as this user: keep this process's environment (the secrets) out of its
    # reach through /proc (compile/sandbox.py, D-84). A no-op off Linux.
    log.info("worker.hardened", nondumpable=harden())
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

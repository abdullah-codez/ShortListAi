"""Compile worker (`make compiler`, M1-T4; docs/SECURITY.md → Compile sandbox).

Loop: claim a `jobs(kind='compile')` row, scan the LaTeX for forbidden constructs, compile it
with Tectonic (`--untrusted --synctex`, a minimal environment, a wall-clock timeout and process
limits), enforce the output limits before rendering anything, store the PDF, LaTeX, SyncTeX,
page images and layout map under `outputs/{user}/{document}/v{version}/`, and record a
`compiled` event (carrying the layout map) or a `failed` one. The LaTeX is scanned as sent, then
a marked copy is compiled for the layout map (compile/layout.py, D-56); `resume.tex` is the
unmarked original.

A LaTeX problem is the document's fault: the job fails at once and the user gets the error.
Anything else (storage, a missing Tectonic, a crash in our own code) is ours: the job is retried
with backoff, and the user hears only when the attempts run out. Tectonic's messages can echo
document text, so they go only into the user's own event, never into logs or `last_error`.
Every job update is fenced on this worker's lock, and a finished job's LaTeX is dropped (D-54).
"""

import argparse
import asyncio
import contextlib
import json
import os
import signal
import socket
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import AsyncConnection
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from shortlist.compile.layout import (
    LayoutError,
    LayoutMap,
    PageSize,
    build_layout,
    instrument,
)
from shortlist.compile.pages import glyph_boxes, page_count, page_sizes, png_bytes, render_pages
from shortlist.compile.sandbox import harden
from shortlist.compile.scan import scan
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import CompileFailed, CompileOutput, FailureKind, compile_tex
from shortlist.config import ConfigError, Settings, compile_env, get_settings
from shortlist.docmodel.fonts import catalogue
from shortlist.logs import configure_logging, get_logger
from shortlist.store.events import add_event
from shortlist.store.jobs import Job, channel, claim, complete, fail, reap_stale
from shortlist.store.payloads import CompilePayload
from shortlist.store.repos import documents
from shortlist.store.storage import Storage, StorageError, make_storage, output_prefix

HANDLED_KINDS = ("compile",)
MAX_OUTPUT_BYTES = 10 * 1024 * 1024  # SECURITY.md
MAX_PAGES = 4  # SECURITY.md
PAGE_DPI = 110  # D-54: sharp enough for the studio overlay at 100% zoom
IDLE_WAIT_S = 5.0  # wait for a NOTIFY this long before polling again
SCRUB = ("tex",)  # payload keys dropped once a job is finished (D-54)

log = get_logger(__name__)


@dataclass(frozen=True)
class Compiled:
    prefix: str
    pages: int
    layout: LayoutMap


class _Target(BaseModel):
    """Who to tell about a job whose payload is otherwise unusable."""

    model_config = ConfigDict(extra="ignore")

    user_id: UUID
    document_id: UUID
    version: int


def _assets(fonts: Sequence[str]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    cat = catalogue()
    for family in fonts:
        out.update(cat.get(family).assets())  # KeyError: unknown family, a bad payload
    return out


def check_limits(out: CompileOutput, pages: int) -> None:
    if len(out.pdf) > MAX_OUTPUT_BYTES or len(out.synctex_gz) > MAX_OUTPUT_BYTES:
        raise CompileFailed(FailureKind.TOO_LARGE, "the output is larger than 10 MB")
    if pages > MAX_PAGES:
        raise CompileFailed(
            FailureKind.TOO_MANY_PAGES, f"the PDF has {pages} pages (max {MAX_PAGES})"
        )


def _check_and_store(out: CompileOutput, payload: CompilePayload, storage: Storage) -> Compiled:
    """Blocking: limits first (counting pages renders nothing), then images and uploads."""
    check_limits(out, page_count(out.pdf))
    sizes = [PageSize(w=w, h=h) for w, h in page_sizes(out.pdf)]
    layout = build_layout(out.aux, sizes, payload.version, glyph_boxes(out.pdf))
    images = render_pages(out.pdf, PAGE_DPI, color=True)
    prefix = output_prefix(payload.user_id, payload.document_id, payload.version)
    storage.put("outputs", f"{prefix}/resume.pdf", out.pdf, "application/pdf")
    storage.put("outputs", f"{prefix}/resume.tex", payload.tex.encode("utf-8"), "text/x-tex")
    storage.put("outputs", f"{prefix}/resume.synctex.gz", out.synctex_gz, "application/gzip")
    for n, image in enumerate(images, start=1):
        storage.put("outputs", f"{prefix}/page-{n}.png", png_bytes(image), "image/png")
    layout_json = json.dumps(layout.model_dump(mode="json"), separators=(",", ":"))
    storage.put("outputs", f"{prefix}/layout.json", layout_json.encode("utf-8"), "application/json")
    return Compiled(prefix=prefix, pages=len(images), layout=layout)


def compile_document(
    tex: str, spans: dict[str, tuple[int, int]], fonts: Sequence[str], settings: Settings
) -> CompileOutput:
    """Blocking: scan `tex`, mark a copy for the layout map and compile it. Raises CompileFailed.

    The one compile path for user documents (the worker) and the image warm-up, so the bundle
    baked into the compiler image holds exactly what real jobs load (D-84)."""
    violations = scan(tex)
    if violations:
        first = violations[0]
        raise CompileFailed(
            FailureKind.FORBIDDEN_PRIMITIVE, f"{first.what} isn't allowed", line=first.line
        )
    marked = instrument(tex, spans)
    if scan(marked):  # ours; a span that cut a command shows here
        raise LayoutError("the marked document doesn't pass the scan")
    return compile_tex(
        marked,
        tectonic=settings.tectonic_bin,
        timeout_s=settings.compile_timeout_s,
        assets={**_assets(fonts), **SUPPORT_ASSETS},
        env=compile_env(),
        only_cached=settings.tectonic_only_cached,
    )


async def compile_payload(
    payload: CompilePayload, *, storage: Storage, settings: Settings
) -> Compiled:
    """Scan, compile, check and store one document version. Raises CompileFailed or StorageError."""
    out = await asyncio.to_thread(
        compile_document, payload.tex, payload.spans, payload.fonts, settings
    )
    return await asyncio.to_thread(_check_and_store, out, payload, storage)


def _event_base(target: _Target | CompilePayload) -> dict[str, JsonValue]:
    return {"document_id": str(target.document_id), "version": target.version}


async def _failed_event(
    conn: AsyncConnection, target: _Target | CompilePayload, kind: str, message: str,
    line: int | None = None,
) -> None:  # fmt: skip
    error: dict[str, JsonValue] = {
        "code": "compile_failed",
        "message": message,  # user content: shown to that user only, never logged
        "detail": {"kind": kind, "line": line},
    }
    await add_event(
        conn,
        user_id=target.user_id,
        type="failed",
        document_id=target.document_id,
        payload={**_event_base(target), "error": error},
    )


def _target(job: Job) -> _Target | None:
    try:
        return _Target.model_validate(job.payload)
    except ValidationError:
        return None


async def _fail(
    conn: AsyncConnection, job: Job, error: str, *, retry: bool, kind: str, message: str,
    line: int | None = None,
) -> str | None:  # fmt: skip
    """Fail or requeue the job; when that is final, tell its owner. Both in one transaction."""
    async with conn.transaction():
        status = await fail(conn, job, error, retry=retry, scrub=SCRUB)
        if status == "failed" and (target := _target(job)) is not None:
            await _failed_event(conn, target, kind, message, line)
            await documents.set_compile_result(
                conn, user_id=target.user_id, document_id=target.document_id,
                version=target.version, ok=False, error=kind,
            )  # fmt: skip
    return status


async def _reap(conn: AsyncConnection) -> None:
    async with conn.transaction():
        for job in await reap_stale(conn, "compile", scrub=SCRUB):
            if (target := _target(job)) is not None:
                await _failed_event(conn, target, "stale", "the compile didn't finish; try again")
                await documents.set_compile_result(
                    conn, user_id=target.user_id, document_id=target.document_id,
                    version=target.version, ok=False, error="stale",
                )  # fmt: skip
            log.warning("compile.stale_exhausted", job_id=job.id)


async def run_once(
    conn: AsyncConnection, *, worker: str, storage: Storage, settings: Settings
) -> bool:
    """Process one compile job if there is one. Returns whether a job was taken."""
    await _reap(conn)
    async with conn.transaction():
        job = await claim(conn, "compile", worker)
    if job is None:
        return False
    started = time.monotonic()
    try:
        payload = CompilePayload.model_validate(job.payload)
        catalogue_ids = await asyncio.to_thread(lambda: {f.id for f in catalogue().families})
        if not set(payload.fonts) <= catalogue_ids:
            raise ValueError("unknown font family")
    except (ValidationError, ValueError):
        await _fail(
            conn, job, "invalid_payload", retry=False, kind="invalid_payload",
            message="the document couldn't be compiled (internal error)",
        )  # fmt: skip
        log.warning("compile.invalid_payload", job_id=job.id)
        return True
    fields = {"job_id": job.id, "document_id": str(payload.document_id), "version": payload.version}
    try:
        result = await compile_payload(payload, storage=storage, settings=settings)
    except CompileFailed as exc:
        if exc.kind is FailureKind.TECTONIC_MISSING:  # ours, not the document's
            status = await _fail(
                conn, job, f"transient:{exc.kind}", retry=True, kind="internal",
                message="the compiler is unavailable; try again later",
            )  # fmt: skip
            log.error("compile.tectonic_missing", status=status, **fields)
            return True
        status = await _fail(
            conn, job, f"compile_failed:{exc.kind}", retry=False, kind=str(exc.kind),
            message=exc.message, line=exc.line,
        )  # fmt: skip
        log.info("compile.failed", kind=str(exc.kind), line=exc.line, lost=status is None, **fields)
        return True
    except LayoutError:  # deterministic (bad spans, no marks): retrying can't help
        status = await _fail(
            conn, job, "layout_error", retry=False, kind="internal",
            message="the document couldn't be compiled (internal error)",
        )  # fmt: skip
        log.error("compile.layout_error", status=status, **fields)
        return True
    except Exception as exc:  # noqa: BLE001 - any other error is ours: retry, never crash the loop
        status = await _fail(
            conn, job, f"transient:{type(exc).__name__}", retry=True, kind="internal",
            message="the document couldn't be compiled (internal error)",
        )  # fmt: skip
        transient = isinstance(exc, StorageError | OSError)
        log.warning(
            "compile.retry" if transient else "compile.error",
            error=type(exc).__name__, status=status, **fields,
        )  # fmt: skip
        return True
    async with conn.transaction():
        if not await complete(conn, job, scrub=SCRUB):  # another worker owns it now
            log.warning("compile.lock_lost", **fields)
            return True
        await documents.set_compile_result(  # a version that isn't stored (tests) is a no-op
            conn, user_id=payload.user_id, document_id=payload.document_id,
            version=payload.version, ok=True, pdf_path=f"{result.prefix}/resume.pdf",
            tex_path=f"{result.prefix}/resume.tex",
            layout_map=result.layout.model_dump(mode="json"), page_count=result.pages,
        )  # fmt: skip
        await add_event(
            conn,
            user_id=payload.user_id,
            type="compiled",
            document_id=payload.document_id,
            payload={
                **_event_base(payload),
                "pages": result.pages,
                "pdf_path": f"{result.prefix}/resume.pdf",
                "tex_path": f"{result.prefix}/resume.tex",
                "synctex_path": f"{result.prefix}/resume.synctex.gz",
                "page_paths": [f"{result.prefix}/page-{n}.png" for n in range(1, result.pages + 1)],
                "layout_path": f"{result.prefix}/layout.json",
                "layout_map": result.layout.model_dump(mode="json"),
            },
        )
    log.info(
        "compile.done", pages=result.pages, ms=int((time.monotonic() - started) * 1000), **fields
    )
    return True


async def serve(settings: Settings, *, once: bool = False) -> None:
    """Process compile jobs until stopped (or, with `once`, until the queue is empty).

    SIGTERM/SIGINT stop the loop between jobs, so a container stop doesn't strand a job.
    """
    worker = f"compile@{socket.gethostname()}:{os.getpid()}"
    storage = make_storage(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):  # Windows
            loop.add_signal_handler(sig, stop.set)
    async with await AsyncConnection.connect(
        settings.require_database_url(), autocommit=True
    ) as conn:
        await conn.execute(f"listen {channel('compile')}")
        while not stop.is_set():
            took = await run_once(conn, worker=worker, storage=storage, settings=settings)
            if took:
                continue
            if once:
                return
            async for _ in conn.notifies(timeout=IDLE_WAIT_S, stop_after=1):
                pass


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ShortListAI compile worker.")
    parser.add_argument("--once", action="store_true", help="drain the queue, then exit")
    args = parser.parse_args(argv)
    configure_logging()
    # Tectonic runs as this user: keep this process's environment (the secrets) out of its
    # reach through /proc (compile/sandbox.py, D-84). A no-op off Linux.
    log.info("compile.hardened", nondumpable=harden())
    try:
        # psycopg's async mode needs a selector event loop (Windows defaults to proactor).
        asyncio.run(serve(get_settings(), once=args.once), loop_factory=asyncio.SelectorEventLoop)
    except ConfigError as exc:
        log.error("compile.config", error=str(exc))
        return 1
    except psycopg.OperationalError:
        log.error("compile.db_unreachable")
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

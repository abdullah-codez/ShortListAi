"""Compile worker (`make compiler`, M1-T4; docs/SECURITY.md → Compile sandbox).

Loop: claim a `jobs(kind='compile')` row, scan the LaTeX for forbidden primitives, compile it
with Tectonic (`--untrusted --synctex`, a minimal environment, a wall-clock timeout), enforce the
output limits, store the PDF, LaTeX, SyncTeX and page images under
`outputs/{user}/{document}/v{version}/`, and record a `compiled` or `failed` run event.

A LaTeX problem is the document's fault: the job fails at once and the user gets the error.
Storage or connection trouble is ours: the job is retried with backoff. Tectonic's messages can
echo document text, so they go only into the user's own event, never into logs or `last_error`.
"""

import argparse
import asyncio
import socket
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import AsyncConnection
from pydantic import JsonValue, ValidationError

from shortlist.compile.pages import png_bytes, render_pages
from shortlist.compile.scan import scan
from shortlist.compile.tectonic import CompileFailed, CompileOutput, FailureKind, compile_tex
from shortlist.config import ConfigError, Settings, compile_env, get_settings
from shortlist.docmodel.fonts import catalogue
from shortlist.logs import configure_logging, get_logger
from shortlist.store.events import add_event
from shortlist.store.jobs import Job, channel, claim, complete, fail
from shortlist.store.payloads import CompilePayload
from shortlist.store.storage import LocalStorage, Storage, StorageError, output_prefix

HANDLED_KINDS = ("compile",)
MAX_OUTPUT_BYTES = 10 * 1024 * 1024  # SECURITY.md
MAX_PAGES = 4  # SECURITY.md
PAGE_DPI = 110  # preview images: sharp enough for the studio overlay at 100% zoom
IDLE_WAIT_S = 5.0  # wait for a NOTIFY this long before polling again

log = get_logger(__name__)


@dataclass(frozen=True)
class Compiled:
    prefix: str
    pages: int


def _assets(fonts: Sequence[str]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    cat = catalogue()
    for family in fonts:
        out.update(cat.get(family).assets())  # KeyError: unknown family, a bad payload
    return out


def check_limits(out: CompileOutput, pages: int) -> None:
    if len(out.pdf) > MAX_OUTPUT_BYTES:
        raise CompileFailed(FailureKind.TOO_LARGE, "the PDF is larger than 10 MB")
    if pages > MAX_PAGES:
        raise CompileFailed(
            FailureKind.TOO_MANY_PAGES, f"the PDF has {pages} pages (max {MAX_PAGES})"
        )


async def compile_payload(
    payload: CompilePayload, *, storage: Storage, settings: Settings
) -> Compiled:
    """Scan, compile, check and store one document version. Raises CompileFailed or StorageError."""
    violations = scan(payload.tex)
    if violations:
        first = violations[0]
        raise CompileFailed(
            FailureKind.FORBIDDEN_PRIMITIVE, f"{first.what} isn't allowed", line=first.line
        )
    assets = _assets(payload.fonts)
    out = await asyncio.to_thread(
        compile_tex,
        payload.tex,
        tectonic=settings.tectonic_bin,
        timeout_s=settings.compile_timeout_s,
        assets=assets,
        env=compile_env(),
    )
    images = await asyncio.to_thread(render_pages, out.pdf, PAGE_DPI, color=True)
    check_limits(out, len(images))
    prefix = output_prefix(payload.user_id, payload.document_id, payload.version)
    storage.put("outputs", f"{prefix}/resume.pdf", out.pdf, "application/pdf")
    storage.put("outputs", f"{prefix}/resume.tex", payload.tex.encode("utf-8"), "text/x-tex")
    storage.put("outputs", f"{prefix}/resume.synctex.gz", out.synctex_gz, "application/gzip")
    for n, image in enumerate(images, start=1):
        storage.put("outputs", f"{prefix}/page-{n}.png", png_bytes(image), "image/png")
    return Compiled(prefix=prefix, pages=len(images))


def _event_base(payload: CompilePayload) -> dict[str, JsonValue]:
    return {"document_id": str(payload.document_id), "version": payload.version}


async def _record_failure(
    conn: AsyncConnection, job: Job, payload: CompilePayload, exc: CompileFailed
) -> None:
    error: dict[str, JsonValue] = {
        "code": "compile_failed",
        "message": exc.message,  # user content: shown to that user only, never logged
        "detail": {"kind": str(exc.kind), "line": exc.line},
    }
    async with conn.transaction():
        await add_event(
            conn,
            user_id=payload.user_id,
            type="failed",
            document_id=payload.document_id,
            payload={**_event_base(payload), "error": error},
        )
        await fail(conn, job, f"compile_failed:{exc.kind}", retry=False)


async def run_once(
    conn: AsyncConnection, *, worker: str, storage: Storage, settings: Settings
) -> bool:
    """Process one compile job if there is one. Returns whether a job was taken."""
    async with conn.transaction():
        job = await claim(conn, "compile", worker)
    if job is None:
        return False
    started = time.monotonic()
    try:
        payload = CompilePayload.model_validate(job.payload)
        catalogue_ids = {f.id for f in catalogue().families}
        if not set(payload.fonts) <= catalogue_ids:
            raise ValueError("unknown font family")
    except (ValidationError, ValueError):
        async with conn.transaction():
            await fail(conn, job, "invalid_payload", retry=False)
        log.warning("compile.invalid_payload", job_id=job.id)
        return True
    fields = {"job_id": job.id, "document_id": str(payload.document_id), "version": payload.version}
    try:
        result = await compile_payload(payload, storage=storage, settings=settings)
    except CompileFailed as exc:
        await _record_failure(conn, job, payload, exc)
        log.info("compile.failed", kind=str(exc.kind), line=exc.line, **fields)
        return True
    except (StorageError, OSError) as exc:
        async with conn.transaction():
            status = await fail(conn, job, f"transient:{type(exc).__name__}", retry=True)
        log.warning("compile.retry", error=type(exc).__name__, status=status, **fields)
        return True
    async with conn.transaction():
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
            },
        )
        await complete(conn, job.id)
    log.info(
        "compile.done", pages=result.pages, ms=int((time.monotonic() - started) * 1000), **fields
    )
    return True


async def serve(settings: Settings, *, once: bool = False) -> None:
    """Process compile jobs until cancelled (or, with `once`, until the queue is empty)."""
    worker = f"compile@{socket.gethostname()}"
    storage = LocalStorage(settings.storage_local_dir)
    async with await AsyncConnection.connect(
        settings.require_database_url(), autocommit=True
    ) as conn:
        await conn.execute(f"listen {channel('compile')}")
        while True:
            took = await run_once(conn, worker=worker, storage=storage, settings=settings)
            if took:
                continue
            if once:
                return
            try:
                async with asyncio.timeout(IDLE_WAIT_S):
                    async for _ in conn.notifies():
                        break
            except TimeoutError:
                pass


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ShortListAI compile worker.")
    parser.add_argument("--once", action="store_true", help="drain the queue, then exit")
    args = parser.parse_args(argv)
    configure_logging()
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

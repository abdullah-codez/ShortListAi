"""Compile worker against Postgres and Tectonic (M1-T4 done-when: success, timeout, a LaTeX error
with its line, the forbidden-primitive scan; plus limits, claiming, retries and stale locks)."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID

import psycopg
import pytest
from psycopg import AsyncConnection

from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.pages import PNG_SIGNATURE
from shortlist.compile.worker import run_once
from shortlist.config import Settings
from shortlist.store import jobs
from shortlist.store.migrate import apply_pending
from shortlist.store.storage import LocalStorage, StorageError, output_prefix
from tests import jakes_sample
from tests.paths import MIGRATIONS_DIR

pytestmark = pytest.mark.integration
T = TypeVar("T")
USER, DOC = (
    UUID("00000000-0000-4000-8000-0000000000a1"),
    UUID("00000000-0000-4000-8000-0000000000d1"),
)


def run[T](coro_fn: Callable[[], Awaitable[T]]) -> T:
    async def main() -> T:
        return await coro_fn()

    return asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)


@pytest.fixture
def db(fresh_db: str) -> str:
    apply_pending(fresh_db, MIGRATIONS_DIR)
    return fresh_db


def settings(db: str, tectonic: str, tmp_path: Path, **kw: Any) -> Settings:
    return Settings(_env_file=None, database_url=db, tectonic_bin=tectonic,
                    storage_local_dir=tmp_path / "storage", **kw)  # fmt: skip


def payload(tex: str, version: int = 1) -> dict[str, Any]:
    return {"user_id": str(USER), "document_id": str(DOC), "version": version, "tex": tex,
            "fonts": ["latin-modern-roman"]}  # fmt: skip


def plain(body: str) -> str:
    return "\n".join([r"\documentclass{article}", r"\begin{document}", body, r"\end{document}", ""])


async def _enqueue(db: str, *payloads: dict[str, Any]) -> list[int]:
    async with await AsyncConnection.connect(db, autocommit=True) as conn:
        return [await jobs.enqueue(conn, "compile", p) for p in payloads]


async def _drain(db: str, s: Settings, storage: Any = None) -> int:
    store = storage or LocalStorage(s.storage_local_dir)
    taken = 0
    async with await AsyncConnection.connect(db, autocommit=True) as conn:
        while await run_once(conn, worker="test", storage=store, settings=s):
            taken += 1
    return taken


def _rows(db: str, sql: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(db) as conn:
        return conn.execute(sql).fetchall()


def _process(
    db: str, s: Settings, tex: str, storage: Any = None
) -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    run(lambda: _enqueue(db, payload(tex)))
    run(lambda: _drain(db, s, storage))
    (job,) = _rows(db, "select status, attempts, last_error from jobs")
    (event,) = _rows(db, "select type, payload from run_events")
    return job, event


def test_success_stores_outputs_and_records_a_compiled_event(
    db: str, tectonic_bin: str, tmp_path: Path
) -> None:
    s = settings(db, tectonic_bin, tmp_path)
    rendered = JakesAdapter().render(jakes_sample.tree(), jakes_sample.style())
    tex = rendered.tex
    run(lambda: _enqueue(db, {**payload(tex), "spans": rendered.spans}))
    run(lambda: _drain(db, s))
    (job,) = _rows(db, "select status, attempts, last_error from jobs")
    ((kind, body),) = _rows(db, "select type, payload from run_events")
    assert job == ("done", 1, None)
    assert kind == "compiled"
    assert body["pages"] == 1
    store, prefix = LocalStorage(s.storage_local_dir), output_prefix(USER, DOC, 1)
    assert store.get("outputs", f"{prefix}/resume.pdf").startswith(b"%PDF")
    assert store.get("outputs", f"{prefix}/resume.tex").decode("utf-8") == tex
    assert store.get("outputs", f"{prefix}/resume.synctex.gz")[:2] == b"\x1f\x8b"
    layout = body["layout_map"]  # M1-T5: the studio's layout map rides on the event
    assert layout["version"] == 1
    assert set(layout["nodes"]) == set(rendered.line_map)
    assert json.loads(store.get("outputs", body["layout_path"])) == layout
    assert store.get("outputs", f"{prefix}/page-1.png").startswith(PNG_SIGNATURE)
    assert body["page_paths"] == [f"{prefix}/page-1.png"]


def test_a_latex_error_fails_with_its_line_and_no_retry(
    db: str, tectonic_bin: str, tmp_path: Path
) -> None:
    tex = "\\documentclass{article}\n\\begin{document}\nfine\n\n\\undefinedmacro\n\\end{document}\n"
    job, (kind, body) = _process(db, settings(db, tectonic_bin, tmp_path), tex)
    assert job == ("failed", 1, "compile_failed:latex_error")  # no document text in last_error
    assert kind == "failed"
    assert body["error"]["code"] == "compile_failed"
    assert body["error"]["detail"] == {"kind": "latex_error", "line": 5}
    assert "Undefined control sequence" in body["error"]["message"]


def test_a_timeout_fails_the_compile(db: str, tectonic_bin: str, tmp_path: Path) -> None:
    s = settings(db, tectonic_bin, tmp_path, compile_timeout_s=3)
    job, (_kind, body) = _process(db, s, plain(r"\newcommand{\x}{\x}\x"))  # loops forever
    assert job[0] == "failed"
    assert body["error"]["detail"]["kind"] == "timeout"


def test_forbidden_primitives_are_refused_before_tectonic_runs(db: str, tmp_path: Path) -> None:
    # A missing Tectonic would fail as tectonic_missing, so forbidden_primitive proves the
    # scan ran first.
    s = settings(db, "shortlist-no-such-tectonic", tmp_path)
    job, (_kind, body) = _process(db, s, plain("ok\n" + r"\input{/etc/passwd}"))
    assert job == ("failed", 1, "compile_failed:forbidden_primitive")
    assert body["error"]["detail"] == {"kind": "forbidden_primitive", "line": 4}


def test_more_than_four_pages_fails(db: str, tectonic_bin: str, tmp_path: Path) -> None:
    body_tex = "\n".join(["page" + r"\newpage"] * 5)
    _job, (_kind, body) = _process(db, settings(db, tectonic_bin, tmp_path), plain(body_tex))
    assert body["error"]["detail"]["kind"] == "too_many_pages"


def test_an_invalid_payload_fails_and_tells_the_owner_if_known(
    db: str, tectonic_bin: str, tmp_path: Path
) -> None:
    run(lambda: _enqueue(db, {"user_id": "not-a-uuid"}, {**payload("x"), "fonts": ["comic-sans"]}))
    run(lambda: _drain(db, settings(db, tectonic_bin, tmp_path)))
    assert _rows(db, "select status, last_error from jobs order by id") == [
        ("failed", "invalid_payload"), ("failed", "invalid_payload")
    ]  # fmt: skip
    # the first has no usable owner; the second does, so its user hears about it
    ((kind, body),) = _rows(db, "select type, payload from run_events")
    assert (kind, body["error"]["detail"]["kind"]) == ("failed", "invalid_payload")


class BrokenStorage:
    def put(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        raise StorageError("bucket unavailable")

    def get(self, bucket: str, path: str) -> bytes:
        raise StorageError("bucket unavailable")

    def signed_url(self, bucket: str, path: str, expires_s: int = 600) -> str:
        raise StorageError("bucket unavailable")

    def delete_prefix(self, bucket: str, prefix: str) -> None:
        raise StorageError("bucket unavailable")


def test_storage_trouble_is_retried_with_backoff(
    db: str, tectonic_bin: str, tmp_path: Path
) -> None:
    s = settings(db, tectonic_bin, tmp_path)
    run(lambda: _enqueue(db, payload(plain("x"))))
    run(lambda: _drain(db, s, BrokenStorage()))
    (status, attempts, error, later) = _rows(
        db, "select status, attempts, last_error, run_after > now() from jobs"
    )[0]
    assert (status, attempts, error, later) == ("queued", 1, "transient:StorageError", True)
    assert _rows(db, "select count(*) from run_events") == [(0,)]


def test_two_workers_never_claim_the_same_job(db: str) -> None:
    async def scenario() -> tuple[int | None, int | None, int | None]:
        await _enqueue(db, payload("a"), payload("b"))
        async with (
            await AsyncConnection.connect(db) as a,
            await AsyncConnection.connect(db) as b,
        ):  # fmt: skip
            first = await jobs.claim(a, "compile", "a")  # held in a's open transaction
            second = await jobs.claim(b, "compile", "b")
            third = await jobs.claim(b, "compile", "b")
            return (first.id if first else None, second.id if second else None,
                    third.id if third else None)  # fmt: skip

    first, second, third = run(scenario)
    assert first is not None
    assert second is not None
    assert first != second
    assert third is None


def test_a_stale_running_job_is_taken_again(db: str) -> None:
    async def scenario() -> int | None:
        (job_id,) = await _enqueue(db, payload("a"))
        async with await AsyncConnection.connect(db, autocommit=True) as conn:
            await conn.execute(
                "update jobs set status = 'running', locked_at = now() - interval '1 hour'"
                " where id = %s",
                (job_id,),
            )
            job = await jobs.claim(conn, "compile", "rescuer")
            return job.attempts if job else None

    assert run(scenario) == 1

"""Compile worker: fixes from the M1-T4 fidelity review (D-54, D-55).

Scan bypasses can't read a canary file, limits are checked before rendering, attempts are capped
(retries and stale locks), job updates are fenced on the lock, finished jobs drop their LaTeX,
our own errors are retried instead of killing the loop, and RLS keeps jobs and other users'
events away from `authenticated`.
"""

import uuid
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import AsyncConnection

from shortlist.compile import worker as compile_worker
from shortlist.store import jobs
from tests.integration.test_compile_worker import (
    DOC,
    USER,
    _drain,
    _enqueue,
    _process,
    _rows,
    db,
    payload,
    plain,
    run,
    settings,
)

pytestmark = pytest.mark.integration
__all__ = ["db"]  # the fixture, re-exported so pytest finds it here
CANARY = "CANARY-7f3a91"


@pytest.fixture
def canary(tmp_path: Path) -> Path:
    path = tmp_path / "secret.txt"
    path.write_text(CANARY + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "body",
    [
        r"\makeatletter\@@input{<p>}",
        r"\ExplSyntaxOn \file_input:n {<p>} \ExplSyntaxOff",
        r"\begin{input}{<p>}\endgroup",
        r"\begin{special}{pdf:fstream @x (<p>)}\end{special}",
        r"\url{a%}\input{<p>}",  # re-review R1
        r"\providecommand{\verb}{}\verb|%|\input{<p>}",  # R2
        "\\XeTeXinputencoding UTF-7\n+AFw-input{<p>}",  # R3
        r"\edef\cmd{\Uchar92 input{<p>}}\addtocontents{toc}{\cmd}\tableofcontents",  # N1
        r"\^^69nput{<p>}",  # N2
    ],
)
def test_scan_bypasses_cant_read_a_file_outside_the_job(
    db: str, tectonic_bin: str, tmp_path: Path, canary: Path, body: str
) -> None:
    s = settings(db, tectonic_bin, tmp_path)
    job, (kind, event) = _process(db, s, plain(body.replace("<p>", canary.as_posix())))
    assert (job[0], kind) == ("failed", "failed")
    assert event["error"]["detail"]["kind"] == "forbidden_primitive"
    stored = list((tmp_path / "storage").rglob("*")) if (tmp_path / "storage").exists() else []
    assert not [p for p in stored if p.is_file()]


def test_package_preamble_bypass_is_refused(db: str, tectonic_bin: str, tmp_path: Path) -> None:
    tex = "\n".join([
        r"\documentclass{article}", r"\usepackage{catchfile}", r"\begin{document}", "x",
        r"\end{document}", "",
    ])  # fmt: skip
    _job, (_kind, event) = _process(db, settings(db, tectonic_bin, tmp_path), tex)
    assert event["error"]["detail"] == {"kind": "forbidden_primitive", "line": 2}


def test_page_limit_is_checked_before_any_page_is_rendered(
    db: str, tectonic_bin: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_render(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("rendered pages before checking the limit")

    monkeypatch.setattr(compile_worker, "render_pages", no_render)
    body = "\n".join(["page" + r"\newpage"] * 40)
    _job, (_kind, event) = _process(db, settings(db, tectonic_bin, tmp_path), plain(body))
    assert event["error"]["detail"]["kind"] == "too_many_pages"


def test_finished_jobs_drop_their_latex(db: str, tectonic_bin: str, tmp_path: Path) -> None:
    s = settings(db, tectonic_bin, tmp_path)
    run(lambda: _enqueue(db, payload(plain("ok")), payload(plain(r"\undefinedthing"))))
    run(lambda: _drain(db, s))
    rows = _rows(db, "select status, payload ? 'tex', payload->>'user_id' from jobs order by id")
    assert rows == [("done", False, str(USER)), ("failed", False, str(USER))]


class ExplodingStorage:
    def put(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        raise RuntimeError("a bug in our own code")

    def get(self, bucket: str, path: str) -> bytes:
        raise RuntimeError("a bug in our own code")

    def signed_url(self, bucket: str, path: str, expires_s: int = 600) -> str:
        raise RuntimeError("a bug in our own code")

    def delete_prefix(self, bucket: str, prefix: str) -> None:
        raise RuntimeError("a bug in our own code")


def test_our_own_errors_are_retried_then_reported(
    db: str, tectonic_bin: str, tmp_path: Path
) -> None:
    s = settings(db, tectonic_bin, tmp_path)

    async def scenario() -> None:
        async with await AsyncConnection.connect(db, autocommit=True) as conn:
            await jobs.enqueue(conn, "compile", payload(plain("x")), max_attempts=2)
            for _ in range(2):
                assert await compile_worker.run_once(
                    conn, worker="w", storage=ExplodingStorage(), settings=s
                )
                await conn.execute("update jobs set run_after = now()")

    run(scenario)
    assert _rows(db, "select status, attempts, last_error, payload ? 'tex' from jobs") == [
        ("failed", 2, "transient:RuntimeError", False)
    ]
    ((kind, body),) = _rows(db, "select type, payload from run_events")
    assert (kind, body["error"]["detail"]["kind"]) == ("failed", "internal")
    assert "bug" not in body["error"]["message"]


def test_a_missing_tectonic_is_retried_not_blamed_on_the_document(db: str, tmp_path: Path) -> None:
    s = settings(db, str(tmp_path / "no-such-tectonic"), tmp_path)
    run(lambda: _enqueue(db, payload(plain("x"))))
    run(lambda: _drain(db, s))
    assert _rows(db, "select status, last_error from jobs") == [
        ("queued", "transient:tectonic_missing")
    ]
    assert _rows(db, "select count(*) from run_events") == [(0,)]


def test_stale_jobs_stop_being_retaken_when_attempts_run_out(db: str, tmp_path: Path) -> None:
    async def scenario() -> tuple[Any, ...]:
        (job_id,) = await _enqueue(db, payload("a"))
        async with await AsyncConnection.connect(db, autocommit=True) as conn:
            await conn.execute(
                "update jobs set status = 'running', attempts = max_attempts,"
                " locked_by = 'dead', locked_at = now() - interval '1 hour' where id = %s",
                (job_id,),
            )
            async with conn.transaction():
                assert await jobs.claim(conn, "compile", "rescuer") is None
            s = settings(db, "tectonic", tmp_path)
            took = await compile_worker.run_once(
                conn, worker="w", storage=ExplodingStorage(), settings=s
            )
            return (took,)

    assert run(scenario) == (False,)
    assert _rows(db, "select status, last_error, payload ? 'tex' from jobs") == [
        ("failed", "stale:attempts_exhausted", False)
    ]
    ((kind, body),) = _rows(db, "select type, payload from run_events")
    assert (kind, body["error"]["detail"]["kind"]) == ("failed", "stale")


def test_a_worker_that_lost_its_lock_cant_overwrite_the_new_owner(db: str) -> None:
    async def scenario() -> tuple[bool, str | None]:
        await _enqueue(db, payload("a"))
        async with await AsyncConnection.connect(db, autocommit=True) as conn:
            async with conn.transaction():
                slow = await jobs.claim(conn, "compile", "slow")
            assert slow is not None
            # the slow worker overran STALE_LOCK; another worker took the job
            await conn.execute(
                "update jobs set locked_by = 'fast', attempts = attempts + 1 where id = %s",
                (slow.id,),
            )
            done = await jobs.complete(conn, slow)
            failed = await jobs.fail(conn, slow, "late", retry=True)
            return done, failed

    assert run(scenario) == (False, None)
    assert _rows(db, "select status, locked_by, attempts from jobs") == [("running", "fast", 2)]


def test_rls_hides_jobs_and_other_users_events(db: str) -> None:
    other = uuid.uuid4()
    with psycopg.connect(db, autocommit=True) as conn:
        conn.execute("insert into auth.users (id) values (%s), (%s)", (USER, other))
        for user in (USER, other):
            conn.execute(
                "insert into run_events (user_id, document_id, type, payload)"
                " values (%s, %s, 'compiled', '{}')",
                (user, DOC),
            )
        conn.execute("insert into jobs (kind, payload) values ('compile', '{}')")
    with psycopg.connect(db) as conn:
        conn.execute("set local role authenticated")
        conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(USER),))
        assert conn.execute("select user_id from run_events").fetchall() == [(USER,)]
        assert conn.execute("select count(*) from jobs").fetchall() == [(0,)]


def test_newcommand_on_an_existing_command_stops_the_compile(
    db: str, tectonic_bin: str, tmp_path: Path
) -> None:
    """The allow-list counts `\\newcommand` names as the user's own only because LaTeX refuses an
    existing name and Tectonic stops at the first error; keep that true (D-55)."""
    s = settings(db, tectonic_bin, tmp_path)
    job, (kind, event) = _process(db, s, plain(r"\newcommand{\NewDocumentCommand}{}x"))
    assert (job[0], kind) == ("failed", "failed")
    assert event["error"]["detail"]["kind"] == "latex_error"


def test_a_layout_error_fails_at_once_without_retrying(
    db: str, tectonic_bin: str, tmp_path: Path
) -> None:
    """Bad spans are deterministic: retrying would only compile the same failure again (D-56)."""
    s = settings(db, tectonic_bin, tmp_path)
    run(lambda: _enqueue(db, {**payload(plain("x")), "spans": {"ghost": [0, 1]}}))
    run(lambda: _drain(db, s))
    assert _rows(db, "select status, attempts, last_error from jobs") == [
        ("failed", 1, "layout_error")
    ]
    ((kind, body),) = _rows(db, "select type, payload from run_events")
    assert (kind, body["error"]["detail"]["kind"]) == ("failed", "internal")

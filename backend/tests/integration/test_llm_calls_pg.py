"""`llm_calls` rows: metadata only (M2-T4)."""

import contextlib
from collections.abc import AsyncIterator

import psycopg
import pytest

from shortlist.llm.calls import CallRecord, db_recorder
from shortlist.store.migrate import apply_pending
from tests.aio import sync
from tests.paths import MIGRATIONS_DIR

pytestmark = pytest.mark.integration


@sync
async def test_a_call_is_stored_with_metadata_only(fresh_db: str) -> None:
    apply_pending(fresh_db, MIGRATIONS_DIR)

    @contextlib.asynccontextmanager
    async def connect() -> AsyncIterator[psycopg.AsyncConnection]:
        async with await psycopg.AsyncConnection.connect(fresh_db, autocommit=True) as conn:
            yield conn

    await db_recorder(connect)(
        CallRecord(
            role="extract",
            model="deepseek-flash",
            prompt_name="replica_roles",
            prompt_version=1,
            tokens_in=1000,
            tokens_cached=200,
            tokens_out=50,
            cost_usd=0.000123,
            latency_ms=420,
            ok=True,
            error_code=None,
        )
    )
    with psycopg.connect(fresh_db) as conn:
        rows = conn.execute(
            "select role, model, prompt_name, prompt_version, tokens_in, tokens_cached,"
            " tokens_out, cost_usd, latency_ms, ok, error_code from llm_calls"
        ).fetchall()
        columns = {
            r[0]
            for r in conn.execute(
                "select column_name from information_schema.columns where table_name='llm_calls'"
            ).fetchall()
        }
    assert len(rows) == 1
    assert rows[0][:4] == ("extract", "deepseek-flash", "replica_roles", 1)
    assert not columns & {"prompt", "response", "content", "text", "body"}


@sync
async def test_a_failed_attempt_is_stored_with_its_error_code(fresh_db: str) -> None:
    apply_pending(fresh_db, MIGRATIONS_DIR)

    @contextlib.asynccontextmanager
    async def connect() -> AsyncIterator[psycopg.AsyncConnection]:
        async with await psycopg.AsyncConnection.connect(fresh_db, autocommit=True) as conn:
            yield conn

    await db_recorder(connect)(
        CallRecord(
            role="extract",
            model="deepseek-flash",
            prompt_name="replica_roles",
            prompt_version=1,
            tokens_in=None,
            tokens_cached=None,
            tokens_out=None,
            cost_usd=None,
            latency_ms=45000,
            ok=False,
            error_code="timeout",
        )
    )
    with psycopg.connect(fresh_db) as conn:
        row = conn.execute("select ok, error_code, tokens_out, cost_usd from llm_calls").fetchone()
    assert row == (False, "timeout", None, None)

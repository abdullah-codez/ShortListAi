"""Shared fixtures.

Integration tests use their own server URL, `SHORTLIST_TEST_DATABASE_URL` (default: the local
compose Postgres), never the app's `DATABASE_URL`, because they create and drop databases.
When a service is unreachable they skip, unless `SHORTLIST_REQUIRE_SERVICES=1` (set in CI),
in which case they fail.
"""

import os
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import conninfo, sql

REPO_ROOT = Path(__file__).resolve().parents[2]
AUTH_SHIM = REPO_ROOT / "infra" / "postgres" / "init" / "00_supabase_auth_shim.sql"
DEFAULT_TEST_SERVER = "postgresql://postgres:postgres@localhost:5432/shortlist"


def _unavailable(reason: str) -> None:
    if os.environ.get("SHORTLIST_REQUIRE_SERVICES") == "1":
        pytest.fail(f"required service unavailable: {reason}")
    pytest.skip(reason)


@pytest.fixture(scope="session")
def pg_server() -> str:
    url = os.environ.get("SHORTLIST_TEST_DATABASE_URL", DEFAULT_TEST_SERVER)
    try:
        with psycopg.connect(url, connect_timeout=3):
            pass
    except psycopg.OperationalError:
        _unavailable("Postgres not reachable (run `make db-up`)")
    return url


@pytest.fixture
def fresh_db(pg_server: str) -> Iterator[str]:
    """A brand-new database with the dev auth shim applied; dropped afterwards."""
    name = f"shortlist_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(pg_server, autocommit=True) as admin:
        admin.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
    url = conninfo.make_conninfo(pg_server, dbname=name)
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(AUTH_SHIM.read_bytes())
        yield url
    finally:
        with psycopg.connect(pg_server, autocommit=True) as admin:
            admin.execute(
                sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(name))
            )


@pytest.fixture(scope="session")
def tectonic_bin() -> str:
    found = shutil.which("tectonic")
    if found is None:
        _unavailable("tectonic not on PATH")
    assert found is not None
    return found

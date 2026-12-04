"""Shared fixtures.

Integration tests use their own server URL, `SHORTLIST_TEST_DATABASE_URL` (default: the local
compose Postgres), never the app's `DATABASE_URL`, because they create and drop databases.
When a service is unreachable they skip, unless `SHORTLIST_REQUIRE_SERVICES=1` (set in CI),
in which case they fail. A non-local test server is refused unless
`SHORTLIST_TEST_DB_ALLOW_REMOTE=1`, so a stray URL can't create/drop databases on a real host.
"""

import os
import shutil
import uuid
from collections.abc import Iterator

import psycopg
import pytest
import structlog
from psycopg import conninfo, sql

from tests.paths import AUTH_SHIM

DEFAULT_TEST_SERVER = "postgresql://postgres:postgres@127.0.0.1:5432/shortlist?connect_timeout=5"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}  # "postgres": the CI service name


def _unavailable(reason: str) -> None:
    if os.environ.get("SHORTLIST_REQUIRE_SERVICES") == "1":
        pytest.fail(f"required service unavailable: {reason}")
    pytest.skip(reason)


@pytest.fixture(scope="session")
def pg_server() -> str:
    url = os.environ.get("SHORTLIST_TEST_DATABASE_URL", DEFAULT_TEST_SERVER)
    host = conninfo.conninfo_to_dict(url).get("host", "localhost")
    if host not in LOCAL_HOSTS and os.environ.get("SHORTLIST_TEST_DB_ALLOW_REMOTE") != "1":
        pytest.fail(
            f"refusing to create/drop test databases on non-local host {host!r}; "
            "set SHORTLIST_TEST_DB_ALLOW_REMOTE=1 if you really mean it"
        )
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


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        help="rewrite golden files (tests/golden/) from current output; review the diff",
    )


@pytest.fixture
def update_golden(request: pytest.FixtureRequest) -> bool:
    return bool(request.config.getoption("--update-golden"))


@pytest.fixture(autouse=True)
def _fresh_structlog() -> Iterator[None]:
    """A test that calls `configure_logging()` under capsys leaves structlog writing to a stream
    pytest then closes; the next test that logs would crash. Reset it after every test."""
    yield
    structlog.reset_defaults()

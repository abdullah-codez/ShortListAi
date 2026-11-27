"""The dev-only Supabase Auth shim (D-35) provides what migrations and RLS rely on."""

import uuid

import psycopg
import pytest

pytestmark = pytest.mark.integration


def test_auth_uid_is_null_without_claims(fresh_db: str) -> None:
    with psycopg.connect(fresh_db) as conn:
        assert conn.execute("select auth.uid()").fetchone() == (None,)


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("request.jwt.claim.sub", "{sub}"),
        ("request.jwt.claims", '{{"sub": "{sub}", "role": "authenticated"}}'),
    ],
)
def test_auth_uid_reads_the_jwt_sub(fresh_db: str, setting: str, value: str) -> None:
    sub = uuid.uuid4()
    with psycopg.connect(fresh_db) as conn:
        conn.execute("select set_config(%s, %s, true)", (setting, value.format(sub=sub)))
        assert conn.execute("select auth.uid()").fetchone() == (sub,)


def test_users_table_and_roles_exist(fresh_db: str) -> None:
    with psycopg.connect(fresh_db) as conn:
        conn.execute("insert into auth.users (id) values (%s)", (uuid.uuid4(),))
        roles = conn.execute(
            "select rolname, rolbypassrls from pg_roles"
            " where rolname in ('anon', 'authenticated', 'service_role') order by rolname"
        ).fetchall()
    assert roles == [("anon", False), ("authenticated", False), ("service_role", True)]


def test_shim_is_idempotent(fresh_db: str) -> None:
    from tests.conftest import AUTH_SHIM

    with psycopg.connect(fresh_db, autocommit=True) as conn:
        conn.execute(AUTH_SHIM.read_bytes())

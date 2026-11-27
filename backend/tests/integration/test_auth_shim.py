"""The dev-only Supabase Auth shim (D-35) provides what migrations and RLS rely on."""

import uuid

import psycopg
import pytest

from tests.paths import AUTH_SHIM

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
    with psycopg.connect(fresh_db, autocommit=True) as conn:
        conn.execute(AUTH_SHIM.read_bytes())


def test_rls_not_grants_hides_other_users_rows(fresh_db: str) -> None:
    """With Supabase-style grants, `authenticated` can query; only the policy filters rows."""
    me, other = uuid.uuid4(), uuid.uuid4()
    with psycopg.connect(fresh_db, autocommit=True) as conn:
        conn.execute("insert into auth.users (id) values (%s), (%s)", (me, other))
        conn.execute(
            "create table notes (id serial primary key,"
            " user_id uuid not null references auth.users on delete cascade)"
        )
        conn.execute("alter table notes enable row level security")
        conn.execute(
            "create policy notes_owner on notes for all to authenticated"
            " using (user_id = auth.uid()) with check (user_id = auth.uid())"
        )
        conn.execute("insert into notes (user_id) values (%s), (%s)", (me, other))

    with psycopg.connect(fresh_db) as conn:
        conn.execute("set local role authenticated")
        conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(me),))
        rows = conn.execute("select user_id from notes").fetchall()
        assert rows == [(me,)]  # the query ran (grants), and RLS filtered it
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("insert into notes (user_id) values (%s)", (other,))

from pathlib import Path

import psycopg
import pytest

from shortlist.store.migrate import MigrationError, apply_pending

pytestmark = pytest.mark.integration


def _write(d: Path, name: str, body: str) -> None:
    (d / name).write_text(body, encoding="utf-8")


def test_applies_multi_statement_migrations_once(fresh_db: str, tmp_path: Path) -> None:
    _write(
        tmp_path,
        "20260101000000_one.sql",
        "create table t1 (id int primary key);\ninsert into t1 values (1);",
    )
    _write(tmp_path, "20260102000000_two.sql", "create table t2 (id int primary key);")

    applied = apply_pending(fresh_db, tmp_path)
    assert [m.name for m in applied] == ["one", "two"]
    assert apply_pending(fresh_db, tmp_path) == []

    with psycopg.connect(fresh_db) as conn:
        assert conn.execute("select count(*) from t1").fetchone() == (1,)
        rows = conn.execute(
            "select version from shortlist_meta.schema_migrations order by version"
        ).fetchall()
    assert rows == [("20260101000000",), ("20260102000000",)]


def test_failed_migration_rolls_back_and_is_not_recorded(fresh_db: str, tmp_path: Path) -> None:
    _write(tmp_path, "20260101000000_good.sql", "create table t0 (id int);")
    _write(tmp_path, "20260102000000_bad.sql", "create table t3 (id int);\nselect nope;")
    with pytest.raises(MigrationError, match=r"20260102000000_bad\.sql failed.*42703") as info:
        apply_pending(fresh_db, tmp_path)
    assert isinstance(info.value.__cause__, psycopg.errors.UndefinedColumn)
    with psycopg.connect(fresh_db) as conn:
        assert conn.execute("select to_regclass('public.t0')").fetchone() == ("t0",)
        assert conn.execute("select to_regclass('public.t3')").fetchone() == (None,)
        versions = conn.execute("select version from shortlist_meta.schema_migrations").fetchall()
        assert versions == [("20260101000000",)]
        locks = conn.execute("select count(*) from pg_locks where locktype = 'advisory'")
        assert locks.fetchone() == (0,)


def test_concurrent_run_fails_fast(fresh_db: str, tmp_path: Path) -> None:
    from shortlist.store.migrate import LOCK_KEY

    with psycopg.connect(fresh_db, autocommit=True) as holder:
        holder.execute("select pg_advisory_lock(%s)", (LOCK_KEY,))
        with pytest.raises(MigrationError, match="holds the lock"):
            apply_pending(fresh_db, tmp_path)


def test_unreachable_database_is_a_migration_error(tmp_path: Path) -> None:
    with pytest.raises(MigrationError, match="cannot connect"):
        apply_pending("postgresql://nobody:x@127.0.0.1:1/none?connect_timeout=2", tmp_path)


def test_edited_applied_migration_is_refused(fresh_db: str, tmp_path: Path) -> None:
    _write(tmp_path, "20260101000000_one.sql", "create table t4 (id int);")
    apply_pending(fresh_db, tmp_path)
    _write(tmp_path, "20260101000000_one.sql", "create table t4 (id bigint);")
    with pytest.raises(MigrationError, match="edited"):
        apply_pending(fresh_db, tmp_path)


def test_committed_migrations_apply_on_top_of_the_auth_shim(fresh_db: str) -> None:
    apply_pending(fresh_db)  # the real supabase/migrations directory

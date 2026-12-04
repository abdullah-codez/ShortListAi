"""Prepare a local development database (`make dev-setup`).

Creates the database named in `DATABASE_URL` if it doesn't exist, applies the Supabase auth shim
(the `auth` schema real Supabase provides) and runs the migrations. Safe to run again. It refuses a
host that isn't local, so it can't touch a real project.
"""

import sys
from collections.abc import Sequence

import psycopg
from psycopg import conninfo, sql

from shortlist.config import REPO_ROOT, get_settings
from shortlist.store import migrate

SHIM = REPO_ROOT / "infra" / "postgres" / "init" / "00_supabase_auth_shim.sql"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    url = get_settings().require_database_url()
    parts = conninfo.conninfo_to_dict(url)
    host = str(parts.get("host", "localhost"))
    name = str(parts.get("dbname", ""))
    if host not in LOCAL_HOSTS or not name:
        print(f"dev-setup: refusing host {host!r} (it only prepares a local database)")
        return 2
    admin = conninfo.make_conninfo(url, dbname="postgres")
    with psycopg.connect(admin, autocommit=True, connect_timeout=5) as conn:
        exists = conn.execute("select 1 from pg_database where datname = %s", (name,)).fetchone()
        if exists is None:
            conn.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
            print(f"dev-setup: created database {name}")
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as conn:
        conn.execute(SHIM.read_bytes())
    print("dev-setup: auth shim applied")
    return migrate.main([])


if __name__ == "__main__":
    sys.exit(main())

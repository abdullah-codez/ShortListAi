"""Apply SQL migrations from `supabase/migrations/` (`make db-migrate`, docs/DATA_MODEL.md).

- Files are `<YYYYMMDDHHMMSS>_<name>.sql`, applied in version order, each in its own
  transaction, and recorded in `shortlist_meta.schema_migrations` with a SHA-256 checksum.
- Migrations are append-only: an applied file whose checksum changed, or a new file older than
  the newest applied one, is an error. Nothing is applied in either case.
- A session advisory lock serialises concurrent runs.
"""

import argparse
import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import psycopg

from shortlist.config import REPO_ROOT, ConfigError, get_settings
from shortlist.logs import configure_logging, get_logger

DEFAULT_DIR = REPO_ROOT / "supabase" / "migrations"
FILENAME = re.compile(r"^(?P<version>\d{14})_(?P<name>[a-z0-9_]+)\.sql$")
LOCK_KEY = 0x5348_4F52_544C  # arbitrary constant ("SHORTL")

BOOTSTRAP = b"""
create schema if not exists shortlist_meta;
create table if not exists shortlist_meta.schema_migrations (
  version    text primary key,
  name       text not null,
  checksum   text not null,
  applied_at timestamptz not null default now()
);
"""


class MigrationError(RuntimeError):
    """The migrations directory or the database's migration history is inconsistent."""


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    path: Path
    sql: bytes

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql).hexdigest()


def discover(directory: Path) -> list[Migration]:
    """Read and validate every migration file, sorted by version."""
    if not directory.is_dir():
        raise MigrationError(f"migrations directory not found: {directory}")
    found: dict[str, Migration] = {}
    for path in sorted(directory.iterdir()):
        if path.name.startswith("."):
            continue
        match = FILENAME.match(path.name)
        if match is None or not path.is_file():
            raise MigrationError(
                f"unexpected entry {path.name!r}: expected <YYYYMMDDHHMMSS>_<name>.sql"
            )
        version = match["version"]
        if version in found:
            raise MigrationError(f"duplicate migration version {version}")
        found[version] = Migration(version, match["name"], path, path.read_bytes())
    return [found[v] for v in sorted(found)]


def plan(migrations: Sequence[Migration], applied: dict[str, str]) -> list[Migration]:
    """Return the pending migrations, or raise if history and files disagree."""
    by_version = {m.version: m for m in migrations}
    for version, checksum in applied.items():
        current = by_version.get(version)
        if current is None:
            raise MigrationError(f"applied migration {version} is missing from the directory")
        if current.checksum != checksum:
            raise MigrationError(
                f"migration {current.path.name} was edited after being applied; "
                "add a new migration instead"
            )
    pending = [m for m in migrations if m.version not in applied]
    newest = max(applied, default="")
    stale = [m.path.name for m in pending if m.version < newest]
    if stale:
        raise MigrationError(f"pending migrations are older than applied {newest}: {stale}")
    return pending


def apply_pending(conninfo: str, directory: Path = DEFAULT_DIR) -> list[Migration]:
    """Apply pending migrations; every failure surfaces as `MigrationError` naming the cause.

    The advisory lock is session-scoped, so it's released when the connection closes, even if
    the connection breaks mid-run. Use a direct or session-mode connection (not a transaction
    pooler), or the lock means nothing.
    """
    migrations = discover(directory)
    try:
        conn = psycopg.connect(conninfo, autocommit=True, connect_timeout=10)
    except psycopg.OperationalError as exc:
        raise MigrationError(f"cannot connect to the database: {exc}") from exc
    with conn:
        got = conn.execute("select pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()
        if got is None or not got[0]:
            raise MigrationError("another migration run holds the lock; try again later")
        try:
            with conn.transaction():
                conn.execute(BOOTSTRAP)
            rows = conn.execute(
                "select version, checksum from shortlist_meta.schema_migrations"
            ).fetchall()
        except psycopg.Error as exc:
            raise MigrationError(f"cannot read migration history ({exc.sqlstate})") from exc
        pending = plan(migrations, {str(v): str(c) for v, c in rows})
        for m in pending:
            try:
                with conn.transaction():
                    conn.execute(m.sql)
                    conn.execute(
                        "insert into shortlist_meta.schema_migrations (version, name, checksum)"
                        " values (%s, %s, %s)",
                        (m.version, m.name, m.checksum),
                    )
            except psycopg.Error as exc:
                raise MigrationError(
                    f"{m.path.name} failed and was rolled back ({exc.sqlstate}): {exc}"
                ) from exc
    return pending


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply pending SQL migrations.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args(argv)
    configure_logging()
    log = get_logger(__name__)
    try:
        applied = apply_pending(get_settings().require_database_url(), args.dir)
    except (ConfigError, MigrationError) as exc:
        log.error("migrate.failed", error=str(exc))
        return 1
    log.info("migrate.done", applied=[m.path.name for m in applied], count=len(applied))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""The dev-only auth shim (D-35) must never leak into real migrations."""

import re

from tests.paths import MIGRATIONS_DIR

FORBIDDEN = re.compile(
    r"create\s+(or\s+replace\s+)?function\s+auth\.|create\s+schema\s+(if\s+not\s+exists\s+)?auth\b"
    r"|create\s+table\s+(if\s+not\s+exists\s+)?auth\.users",
    re.IGNORECASE,
)


def test_no_migration_recreates_supabase_auth() -> None:
    offenders = [
        p.name for p in MIGRATIONS_DIR.glob("*.sql") if FORBIDDEN.search(p.read_text("utf-8"))
    ]
    assert offenders == []


def test_pattern_catches_the_shim() -> None:
    from tests.paths import AUTH_SHIM

    assert FORBIDDEN.search(AUTH_SHIM.read_text("utf-8"))

"""Repository paths shared by tests."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
AUTH_SHIM = REPO_ROOT / "infra" / "postgres" / "init" / "00_supabase_auth_shim.sql"
MIGRATIONS_DIR = REPO_ROOT / "supabase" / "migrations"

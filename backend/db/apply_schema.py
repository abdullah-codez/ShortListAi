"""Applies backend/db/schema.sql to the hosted Supabase Postgres database.

Needs SUPABASE_DB_URL in .env (Supabase dashboard -> Connect -> "Session
pooler" connection string, with your database password filled in). It is
only used by this one-off setup script, never by the running app.

    pip install "psycopg[binary]"
    python -m backend.db.apply_schema
"""
import os
import sys
from pathlib import Path

from backend.config import settings  # noqa: F401  (loads .env)


def main() -> int:
    db_url = os.getenv("SUPABASE_DB_URL", "").strip()
    if not db_url:
        print("SUPABASE_DB_URL is not set in .env")
        return 1
    try:
        import psycopg
    except ImportError:
        print('psycopg missing: pip install "psycopg[binary]"')
        return 1

    sql = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    try:
        with psycopg.connect(db_url, connect_timeout=20, autocommit=True) as conn:
            conn.execute(sql)
            # Make PostgREST (the REST API the backend uses) see the new tables now.
            conn.execute("notify pgrst, 'reload schema'")
    except Exception as e:
        # Never echo the connection string (it contains the password).
        print(f"Failed to apply schema: {type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}")
        return 1
    print("Schema applied. Now run: python -m backend.db.check_supabase")
    return 0


if __name__ == "__main__":
    sys.exit(main())

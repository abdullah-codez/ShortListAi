"""Print a short-lived sign-in token for local development (`make dev-token`).

The web app takes its bearer token from the browser's localStorage (`shortlist.token`) until
Supabase sign-in is wired in (M5). This mints one with the project's JWT secret, so it works only
on a machine that already has that secret. With a database configured it also adds the user to
the local `auth.users`. It never runs in the API.
"""

import argparse
import sys
import time
import uuid
from collections.abc import Sequence

import jwt
import psycopg

from shortlist.config import get_settings

DEV_USER = uuid.UUID("00000000-0000-0000-0000-00000000d3a1")  # a fixed local user
TTL_S = 8 * 3600


def mint(
    secret: str, user: uuid.UUID = DEV_USER, ttl_s: int = TTL_S, now: float | None = None
) -> str:
    issued = int(now if now is not None else time.time())
    claims = {"sub": str(user), "aud": "authenticated", "role": "authenticated",
              "iat": issued, "exp": issued + ttl_s}  # fmt: skip
    return jwt.encode(claims, secret, algorithm="HS256")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mint a local dev token.")
    parser.add_argument("--user", type=uuid.UUID, default=DEV_USER)
    args = parser.parse_args(argv)
    settings = get_settings()
    print(mint(settings.require_jwt_secret(), args.user))
    if settings.database_url:
        _ensure_user(settings.database_url, args.user)
    return 0


def _ensure_user(database_url: str, user: uuid.UUID) -> None:
    """Make sure the local database knows the user (its tables reference `auth.users`)."""
    try:
        with psycopg.connect(database_url, autocommit=True, connect_timeout=3) as conn:
            conn.execute(
                "insert into auth.users (id, email) values (%s, %s) on conflict do nothing",
                (user, "dev@example.invalid"),
            )
    except psycopg.Error as exc:
        print(
            f"(could not add the user to the local database: {type(exc).__name__})", file=sys.stderr
        )


if __name__ == "__main__":
    raise SystemExit(main())

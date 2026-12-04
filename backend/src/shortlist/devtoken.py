"""Print a short-lived sign-in token for local development (`make dev-token`).

The web app takes its bearer token from the browser's localStorage (`shortlist.token`) until
Supabase sign-in is wired in (M5). This mints one with the project's JWT secret, so it works only
on a machine that already has that secret. It never runs in the API.
"""

import argparse
import time
import uuid
from collections.abc import Sequence

import jwt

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
    print(mint(get_settings().require_jwt_secret(), args.user))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

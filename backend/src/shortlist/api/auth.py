"""Supabase JWT on every route except health (SECURITY.md → Access control, API.md).

The user id comes from the verified token (`sub`), never from the request. Tokens are HS256,
signed with the project's JWT secret, audience `authenticated`, and must not be expired.
"""

from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Header, Request

from shortlist.api.errors import ApiError
from shortlist.config import Settings, get_settings

AUDIENCE = "authenticated"
LEEWAY_S = 30  # clock skew tolerated on `exp`


def user_from_token(token: str, settings: Settings) -> UUID:
    """The user id a valid token carries, or ApiError(401)."""
    try:
        claims = jwt.decode(
            token, settings.require_jwt_secret(), algorithms=["HS256"], audience=AUDIENCE,
            leeway=LEEWAY_S, options={"require": ["exp", "sub", "aud"]},
        )  # fmt: skip
        return UUID(str(claims["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise ApiError(401, "unauthenticated", "sign in again") from exc


def settings_dep(request: Request) -> Settings:
    override = getattr(request.app.state, "settings", None)
    return override if isinstance(override, Settings) else get_settings()


def current_user(
    settings: Annotated[Settings, Depends(settings_dep)],
    authorization: Annotated[str | None, Header()] = None,
) -> UUID:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, "unauthenticated", "missing bearer token")
    return user_from_token(authorization.removeprefix("Bearer ").strip(), settings)


CurrentUser = Annotated[UUID, Depends(current_user)]

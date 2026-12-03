"""Supabase JWT on every route except health (SECURITY.md → Access control, API.md).

The user id comes from the verified token (`sub`), never from the request. Tokens are HS256,
signed with the project's JWT secret, audience `authenticated`, and must not be expired.
"""

from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, Header, Request

from shortlist.api.errors import ApiError
from shortlist.config import Settings, get_settings

AUDIENCE = "authenticated"
LEEWAY_S = 30  # clock skew tolerated on `exp`


def _decode(token: str, settings: Settings) -> dict[str, Any]:
    try:
        claims: dict[str, Any] = jwt.decode(
            token, settings.require_jwt_secret(), algorithms=["HS256"], audience=AUDIENCE,
            leeway=LEEWAY_S, options={"require": ["exp", "sub", "aud"]},
        )  # fmt: skip
        UUID(str(claims["sub"]))
        float(claims["exp"])
        return claims
    except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
        raise ApiError(401, "unauthenticated", "sign in again") from exc


def token_claims(token: str, settings: Settings) -> tuple[UUID, float]:
    """(user id, expiry as a Unix time) of a valid token, or ApiError(401)."""
    claims = _decode(token, settings)
    return UUID(str(claims["sub"])), float(claims["exp"]) + LEEWAY_S


def user_from_token(token: str, settings: Settings) -> UUID:
    """The user id a valid token carries, or ApiError(401)."""
    return token_claims(token, settings)[0]


def settings_dep(request: Request) -> Settings:
    override = getattr(request.app.state, "settings", None)
    return override if isinstance(override, Settings) else get_settings()


def current_claims(
    settings: Annotated[Settings, Depends(settings_dep)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, "unauthenticated", "missing bearer token")
    return _decode(authorization.removeprefix("Bearer ").strip(), settings)


def current_user(claims: Annotated[dict[str, Any], Depends(current_claims)]) -> UUID:
    return UUID(str(claims["sub"]))


CurrentUser = Annotated[UUID, Depends(current_user)]
Claims = Annotated[dict[str, Any], Depends(current_claims)]

"""`/v1/health`, `/v1/me` and, with local storage only, the signed dev file route."""

import contextlib
import shutil
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response
from psycopg import AsyncConnection

from shortlist.api.auth import Claims, CurrentUser
from shortlist.api.deps import Db, SettingsDep, StorageDep
from shortlist.api.errors import ApiError
from shortlist.store.storage import LocalStorage, StorageError

router = APIRouter(tags=["misc"])
DAILY_TAILOR_RUNS = 10  # the user's chosen default (DATA_MODEL.md → Quota)


@router.get("/v1/health")
async def health(settings: SettingsDep) -> dict[str, Any]:
    """No auth, no secrets (API.md). A database outage reports `degraded`, not a 500."""
    db_ok = False
    with contextlib.suppress(Exception):
        url = settings.require_database_url()
        async with await AsyncConnection.connect(url, connect_timeout=3) as conn:
            db_ok = (await (await conn.execute("select 1")).fetchone()) == (1,)
    return {
        "status": "ok" if db_ok else "degraded",
        "db": db_ok,
        "storage": settings.storage_backend,
        "compiler": shutil.which(settings.tectonic_bin) is not None,
        "llm": {"provider": None, "reachable": False},  # no model calls until M3
    }


@router.get("/v1/me")
async def me(user: CurrentUser, claims: Claims, conn: Db) -> dict[str, Any]:
    row = await (
        await conn.execute(
            "select coalesce((select tailor_runs from usage_daily"
            "                 where user_id = %s and day = current_date), 0),"
            " (select daily_quota_override from profiles where user_id = %s)",
            (user, user),
        )
    ).fetchone()
    used, override = (row[0], row[1]) if row else (0, None)
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    email = claims.get("email") if isinstance(claims.get("email"), str) else None
    limit = override if override is not None else DAILY_TAILOR_RUNS
    quota = {"used": int(used), "limit": limit, "resets_at": tomorrow.isoformat()}
    return {"user_id": str(user), "email": email, "quota": quota}


@router.get("/v1/dev/files/{bucket}/{path:path}")
async def dev_file(
    bucket: str, path: str, expires: int, sig: str, storage: StorageDep, request: Request
) -> Response:
    """Serves LocalStorage files for links from `LocalStorage.signed_url` (development only)."""
    if not isinstance(storage, LocalStorage) or bucket not in ("uploads", "outputs"):
        raise ApiError(404, "not_found", "no such file")
    if not storage.verify(bucket, path, expires, sig):
        raise ApiError(404, "not_found", "the link has expired")
    try:
        data = storage.get(bucket, path)  # type: ignore[arg-type]
    except StorageError as exc:
        raise ApiError(404, "not_found", "no such file") from exc
    kind = "application/pdf" if path.endswith(".pdf") else "image/png" if path.endswith(".png") \
        else "application/octet-stream"  # fmt: skip
    return Response(data, media_type=kind)

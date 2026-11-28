"""`/v1/health`, `/v1/me` and, with local storage only, the signed dev file route."""

import shutil
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from shortlist.api.auth import CurrentUser
from shortlist.api.deps import Db, SettingsDep, StorageDep
from shortlist.api.errors import ApiError
from shortlist.store.storage import LocalStorage, StorageError

router = APIRouter(tags=["misc"])
DAILY_TAILOR_RUNS = 10  # the user's chosen default (DATA_MODEL.md → Quota)


@router.get("/v1/health")
async def health(conn: Db, settings: SettingsDep) -> dict[str, Any]:
    """No auth, no secrets (API.md)."""
    db_ok = (await (await conn.execute("select 1")).fetchone()) == (1,)
    return {
        "status": "ok" if db_ok else "degraded",
        "db": db_ok,
        "storage": settings.storage_backend,
        "compiler": shutil.which(settings.tectonic_bin) is not None,
        "llm": {"provider": None, "reachable": False},  # no model calls until M3
    }


@router.get("/v1/me")
async def me(user: CurrentUser, conn: Db) -> dict[str, Any]:
    row = await (
        await conn.execute(
            "select tailor_runs from usage_daily where user_id = %s and day = current_date",
            (user,),
        )
    ).fetchone()
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).replace(hour=0, minute=0, second=0,
                                                               microsecond=0)  # fmt: skip
    return {"user_id": str(user), "email": None,
            "quota": {"used": int(row[0]) if row else 0, "limit": DAILY_TAILOR_RUNS,
                      "resets_at": tomorrow.isoformat()}}  # fmt: skip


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

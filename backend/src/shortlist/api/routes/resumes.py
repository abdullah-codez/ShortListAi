"""`/v1/resumes` (API.md → Resumes). Upload validation happens before anything is stored
(SECURITY.md, v1 bug S4); ingest runs in the job worker."""

import asyncio
from datetime import timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, File, UploadFile

from shortlist.api.auth import CurrentUser
from shortlist.api.deps import Db, SettingsDep, StorageDep
from shortlist.api.errors import ApiError
from shortlist.api.services import check_upload
from shortlist.store import jobs
from shortlist.store.repos import resumes
from shortlist.store.storage import upload_path

router = APIRouter(prefix="/v1/resumes", tags=["resumes"])
CHUNK = 64 * 1024


async def _read_limited(file: UploadFile, limit: int) -> bytes:
    """Read at most limit + 1 bytes: never buffer an unbounded body (SECURITY.md)."""
    data = bytearray()
    while len(data) <= limit:
        chunk = await file.read(min(CHUNK, limit + 1 - len(data)))
        if not chunk:
            break
        data += chunk
    return bytes(data)


def _summary(r: resumes.Resume) -> dict[str, Any]:
    return {"resume_id": str(r.id), "filename": r.filename, "status": r.status, "tier": r.tier,
            "created_at": r.created_at.isoformat()}  # fmt: skip


@router.post("", status_code=201)
async def upload(
    user: CurrentUser, conn: Db, storage: StorageDep, settings: SettingsDep,
    file: Annotated[UploadFile, File()],
) -> dict[str, str]:  # fmt: skip
    if await resumes.uploads_since(conn, user, timedelta(hours=1)) >= settings.uploads_per_hour:
        raise ApiError(429, "rate_limited", "too many uploads this hour; try again later")
    limit = int(settings.upload_max_mb * 2**20)
    data = await _read_limited(file, limit)
    checked = await asyncio.to_thread(check_upload, data, limit_bytes=limit)
    resume_id = uuid4()
    path = upload_path(user, resume_id)
    await asyncio.to_thread(storage.put, "uploads", path, checked.data, "application/pdf")
    try:
        async with conn.transaction():
            name = (file.filename or "resume.pdf")[:200]
            await resumes.create(conn, user_id=user, resume_id=resume_id, filename=name,
                                 sha256=checked.sha256, storage_path=path)  # fmt: skip
            await jobs.enqueue(conn, "ingest", {"user_id": str(user), "resume_id": str(resume_id)})
    except BaseException:
        # Nothing may point at the file now; never leave an unreachable upload behind (PII).
        await asyncio.to_thread(storage.delete_prefix, "uploads", f"{user}/{resume_id}")
        raise
    return {"resume_id": str(resume_id), "run_id": str(resume_id)}


@router.get("")
async def list_resumes(user: CurrentUser, conn: Db) -> list[dict[str, Any]]:
    return [_summary(r) for r in await resumes.list_for(conn, user)]


@router.get("/{resume_id}")
async def get_resume(resume_id: UUID, user: CurrentUser, conn: Db) -> dict[str, Any]:
    r = await resumes.get(conn, user, resume_id)
    if r is None:
        raise ApiError(404, "not_found", "no such resume")
    return {**_summary(r), "page_count": r.page_count, "adapter": r.adapter,
            "base_document_id": str(r.base_document_id) if r.base_document_id else None,
            "score": r.score, "fonts_substituted": r.fonts_substituted or [],
            "error": r.error}  # fmt: skip

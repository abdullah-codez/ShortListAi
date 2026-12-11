"""`/v1/resumes` (API.md → Resumes). Upload validation happens before anything is stored
(SECURITY.md, v1 bug S4); ingest runs in the job worker."""

import asyncio
from datetime import timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from shortlist.adapters.generic.params import layout_of
from shortlist.adapters.generic.presets import preset_style, presets
from shortlist.api.auth import CurrentUser
from shortlist.api.deps import Db, SettingsDep, StorageDep
from shortlist.api.errors import ApiError
from shortlist.api.services import check_upload, queue_compile
from shortlist.docmodel.models import DocumentVersion
from shortlist.store import jobs
from shortlist.store.repos import documents, resumes
from shortlist.store.storage import output_prefix, review_page_path, upload_path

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


@router.delete("/{resume_id}", status_code=204)
async def delete_resume(
    resume_id: UUID, user: CurrentUser, conn: Db, storage: StorageDep
) -> Response:
    """Delete the resume and everything made from it (SECURITY.md → Delete endpoints): storage
    first (the upload, page images and every document's outputs), then the rows. If storage
    fails the rows stay, so the user can retry; nothing is left that a row no longer points at."""
    owns = await resumes.owned(conn, user, resume_id)
    if owns is None:
        raise ApiError(404, "not_found", "no such resume")
    await asyncio.to_thread(storage.delete_prefix, "uploads", f"{user}/{resume_id}")
    for document_id in owns.document_ids:
        await asyncio.to_thread(storage.delete_prefix, "outputs", f"{user}/{document_id}")
    async with conn.transaction():
        await resumes.delete(conn, user, resume_id, owns)
    return Response(status_code=204)


# ---------------------------------------------------------------- review (API.md → Resumes)


class TemplateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adapter: str
    preset: str | None = None


async def _resume(conn: Any, user: UUID, resume_id: UUID) -> resumes.Resume:
    r = await resumes.get(conn, user, resume_id)
    if r is None:
        raise ApiError(404, "not_found", "no such resume")
    return r


@router.get("/{resume_id}/review")
async def review(
    resume_id: UUID, user: CurrentUser, conn: Db, storage: StorageDep
) -> dict[str, Any]:
    """Original and replica pages side by side, with the reasons to look (signed links, 10 min)."""
    r = await _resume(conn, user, resume_id)
    if r.status not in ("ready", "needs_review", "unsupported"):
        raise ApiError(409, "not_ready", "this resume isn't ready to review yet")
    info: dict[str, Any] = r.score or {}
    original = [
        await asyncio.to_thread(storage.signed_url, "outputs", review_page_path(user, resume_id, n))
        for n in range(1, int(info.get("original_pages") or 0) + 1)
        if r.tier == "B"
    ]
    replica: list[str] = []
    replica_ready = False
    if r.base_document_id is not None:
        stored = await documents.get(conn, user, r.base_document_id)
        if stored is not None and stored.compile_status == "ok" and stored.page_count:
            prefix = output_prefix(user, r.base_document_id, stored.version.version)
            replica = [
                await asyncio.to_thread(storage.signed_url, "outputs", f"{prefix}/page-{n}.png")
                for n in range(1, stored.page_count + 1)
            ]
            replica_ready = True
    reasons = list(info.get("reasons") or [])
    if r.status == "unsupported" and r.error:
        reasons.append(str(r.error.get("message", "")))
    return {
        "status": r.status, "tier": r.tier, "original_pages": original, "replica_pages": replica,
        "replica_ready": replica_ready, "reasons": reasons,
        "missing_lines": info.get("missing_lines") or [],
        "fonts_substituted": r.fonts_substituted or [],
        "can_accept": r.base_document_id is not None
        and (bool(info.get("can_accept")) or r.status == "ready"),
        "base_document_id": str(r.base_document_id) if r.base_document_id else None,
    }  # fmt: skip


@router.post("/{resume_id}/accept")
async def accept(resume_id: UUID, user: CurrentUser, conn: Db) -> dict[str, str]:
    """'Looks right': a replica with every line placed becomes the base document. A replica that
    lost text can't be accepted (nothing silent), and a double click changes nothing."""
    r = await _resume(conn, user, resume_id)
    info: dict[str, Any] = r.score or {}
    if r.status == "ready" and r.base_document_id is not None:  # already good (Tier A, or accepted)
        return {"status": "ready"}
    if r.base_document_id is None or not info.get("can_accept"):
        raise ApiError(409, "not_ready", "there is no replica to accept; pick a template or "
                       "upload a different file")  # fmt: skip
    if r.status == "ready":
        return {"status": "ready"}
    if not await resumes.set_status(conn, user_id=user, resume_id=resume_id,
                                    from_status="needs_review", status="ready"):  # fmt: skip
        raise ApiError(409, "not_ready", "this resume can't be accepted now")
    return {"status": "ready"}


@router.post("/{resume_id}/template")
async def pick_template(
    resume_id: UUID, body: TemplateBody, user: CurrentUser, conn: Db
) -> dict[str, str]:  # fmt: skip
    """Switch the base document to a preset of the generic adapter (the template picker). The
    content tree is unchanged; the style is replaced, as a new version, except the arrangement of
    each section's entry rows, which is content layout, not look (D-83)."""
    r = await _resume(conn, user, resume_id)
    if r.base_document_id is None:
        raise ApiError(409, "not_ready", "there is no content to put in a template")
    if body.adapter != "generic" or body.preset not in presets():
        raise ApiError(400, "invalid_input", "choose adapter 'generic' with one of its presets",
                       {"presets": ", ".join(sorted(presets()))})  # fmt: skip
    stored = await documents.get(conn, user, r.base_document_id)
    if stored is None:
        raise ApiError(404, "not_found", "no such document")
    base = stored.version
    # the template sets the look; the base's arrangement of entry rows stays (D-83)
    style = preset_style(body.preset).model_copy(update={"adapter_params": layout_of(base.style)})
    new = DocumentVersion(
        document_id=base.document_id, resume_id=base.resume_id, kind="base",
        version=base.version + 1, parent_version=base.version, tree=base.tree,
        style=style, created_by="studio",
    )  # fmt: skip
    async with conn.transaction():
        try:
            await documents.add_version(conn, user, new)
        except documents.VersionConflict as exc:
            raise ApiError(409, "version_conflict", "the document changed; reload it",
                           {"current_version": exc.current}) from exc  # fmt: skip
        await queue_compile(conn, user, new)
        await conn.execute(
            "update resumes set status = 'ready', adapter = 'generic' where id = %s"
            " and user_id = %s and status in ('ready', 'needs_review', 'unsupported')",
            (resume_id, user),
        )
    return {"status": "ready", "base_document_id": str(base.document_id)}

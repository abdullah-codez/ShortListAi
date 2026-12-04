"""`/v1/documents` (API.md → Documents): read a version, apply studio ops, edit the LaTeX.
Every mutation makes a new version and queues its compile; a `base_version` that isn't the
latest is 409. `PUT /latex` is the `replace_tex` studio op, so one code path owns change status.
"""

import asyncio
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from shortlist.adapters.jakes.parse import TexParseError
from shortlist.api.auth import CurrentUser
from shortlist.api.deps import Db, StorageDep
from shortlist.api.errors import ApiError
from shortlist.api.schemas import DocumentPatch
from shortlist.api.services import adapter_for, queue_compile
from shortlist.docmodel.apply import apply_studio_ops
from shortlist.docmodel.models import DocumentVersion, ReplaceTexOp, StudioOp
from shortlist.docmodel.tree import walk
from shortlist.docmodel.validate import InvalidOp
from shortlist.store.repos import documents

router = APIRouter(prefix="/v1/documents", tags=["documents"])
STUDIO_PER_MINUTE = 120  # SECURITY.md → Uploads: studio mutations 120/minute per user
MAX_OPS = 200


class LatexBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=0)
    tex: str = Field(min_length=1, max_length=200_000)  # ReplaceTexOp's limit


async def _stored(conn: Any, user: UUID, document_id: UUID, version: int | None = None) -> Any:
    stored = await documents.get(conn, user, document_id, version)
    if stored is None:
        raise ApiError(404, "not_found", "no such document or version")
    return stored


async def _base(conn: Any, user: UUID, document_id: UUID, base_version: int) -> DocumentVersion:
    """The latest version, which must be `base_version` (else 409 with the current one)."""
    latest: DocumentVersion = (await _stored(conn, user, document_id)).version
    if latest.version != base_version:
        raise ApiError(409, "version_conflict", "the document changed; reload it",
                       {"current_version": latest.version})  # fmt: skip
    return latest


def _apply(base: DocumentVersion, ops: list[StudioOp]) -> DocumentVersion:
    try:
        return apply_studio_ops(base, ops, parse_tex=adapter_for(base).parse_tex)
    except InvalidOp as exc:
        detail: dict[str, Any] = {"reason": exc.reason, "rule": str(exc.rule)}
        if exc.index is not None:
            detail["index"] = exc.index
        raise ApiError(400, "invalid_op", str(exc), detail) from exc
    except TexParseError as exc:
        raise ApiError(400, "latex_parse_error", exc.message,
                       {"line": exc.line, "col": exc.col}) from exc  # fmt: skip


async def _save(conn: Any, user: UUID, new: DocumentVersion) -> int:
    if await documents.studio_versions_since(conn, user, 60) >= STUDIO_PER_MINUTE:
        raise ApiError(429, "rate_limited", "too many edits; wait a moment")
    async with conn.transaction():
        try:
            await documents.add_version(conn, user, new)
        except documents.VersionConflict as exc:
            raise ApiError(409, "version_conflict", "the document changed; reload it",
                           {"current_version": exc.current}) from exc  # fmt: skip
        await queue_compile(conn, user, new)
    return new.version


class RevertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_version: int = Field(ge=0)


@router.get("")
async def list_documents(user: CurrentUser, conn: Db) -> list[dict[str, Any]]:
    """The user's documents, newest first (the returning-user screen)."""
    return await documents.list_for(conn, user)


@router.post("/{document_id}/revert")
async def revert(
    document_id: UUID, body: RevertBody, user: CurrentUser, conn: Db
) -> dict[str, int]:
    """Undo and redo are versions: a new latest version that copies `to_version` (API.md)."""
    latest: DocumentVersion = (await _stored(conn, user, document_id)).version
    target: DocumentVersion = (await _stored(conn, user, document_id, body.to_version)).version
    new = DocumentVersion.model_validate(
        {**target.model_dump(mode="json"), "version": latest.version + 1,
         "parent_version": latest.version, "created_by": "studio"}
    )  # fmt: skip
    return {"version": await _save(conn, user, new)}


@router.get("/{document_id}/export")
async def export(
    document_id: UUID, user: CurrentUser, conn: Db, storage: StorageDep,
    format: str = "pdf", version: int | None = None,
) -> Response:  # fmt: skip
    stored = await _stored(conn, user, document_id, version)
    if format == "tex":
        doc = stored.version
        tex = adapter_for(doc).render(doc.tree, doc.style).tex
        return Response(tex, media_type="application/x-tex", headers={
            "Content-Disposition": 'attachment; filename="resume.tex"'})  # fmt: skip
    if format != "pdf":
        raise ApiError(400, "invalid_input", "format must be pdf or tex")
    if not stored.pdf_path:
        raise ApiError(409, "not_ready", "this version hasn't finished compiling")
    url = await asyncio.to_thread(storage.signed_url, "outputs", stored.pdf_path)
    return RedirectResponse(url, status_code=302)


@router.get("/{document_id}")
async def get_document(
    document_id: UUID, user: CurrentUser, conn: Db, storage: StorageDep, version: int | None = None
) -> dict[str, Any]:
    stored = await _stored(conn, user, document_id, version)
    pdf_url = (
        await asyncio.to_thread(storage.signed_url, "outputs", stored.pdf_path)
        if stored.pdf_path else None
    )  # fmt: skip
    return {**stored.version.model_dump(mode="json"), "pdf_url": pdf_url,
            "layout_map": stored.layout_map, "tex_line_map": stored.tex_line_map,
            "compile_status": stored.compile_status}  # fmt: skip


@router.patch("/{document_id}")
async def patch_document(
    document_id: UUID, body: DocumentPatch, user: CurrentUser, conn: Db
) -> dict[str, int]:
    if len(body.ops) > MAX_OPS:
        raise ApiError(400, "invalid_input", f"at most {MAX_OPS} ops per request")
    base = await _base(conn, user, document_id, body.base_version)
    return {"version": await _save(conn, user, _apply(base, list(body.ops)))}


@router.get("/{document_id}/latex")
async def get_latex(
    document_id: UUID, user: CurrentUser, conn: Db, version: int | None = None
) -> dict[str, Any]:
    base: DocumentVersion = (await _stored(conn, user, document_id, version)).version
    rendered = adapter_for(base).render(base.tree, base.style)
    return {"tex": rendered.tex, "line_map": rendered.line_map}


@router.put("/{document_id}/latex")
async def put_latex(
    document_id: UUID, body: LatexBody, user: CurrentUser, conn: Db
) -> dict[str, Any]:
    base = await _base(conn, user, document_id, body.base_version)
    new = _apply(base, [ReplaceTexOp(op="replace_tex", tex=body.tex)])
    raw_nodes = sorted(_raw_ids(new) - _raw_ids(base))
    return {"version": await _save(conn, user, new), "raw_nodes": raw_nodes}


def _raw_ids(version: DocumentVersion) -> set[str]:
    """Ids of `raw` nodes: what the parser couldn't map back to the tree (API.md)."""
    return {n.id for n in walk(version.tree.root) if n.kind == "raw"}

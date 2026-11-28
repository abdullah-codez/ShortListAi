"""`/v1/documents` (API.md → Documents): read a version, apply studio ops, edit the LaTeX.
Every mutation makes a new version and queues its compile; a stale `base_version` is 409."""

import asyncio
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from shortlist.adapters.jakes.parse import TexParseError
from shortlist.api.auth import CurrentUser
from shortlist.api.deps import Db, StorageDep
from shortlist.api.errors import ApiError
from shortlist.api.services import adapter_for, queue_compile
from shortlist.docmodel.apply import apply_studio_ops
from shortlist.docmodel.models import DocumentVersion, StudioOp
from shortlist.docmodel.validate import InvalidOp
from shortlist.store.repos import documents

router = APIRouter(prefix="/v1/documents", tags=["documents"])
TEX_MAX = 500_000
STUDIO_PER_MINUTE = 120  # SECURITY.md → Uploads: studio mutations 120/minute per user


class PatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=0)
    ops: list[StudioOp] = Field(min_length=1, max_length=200)


class LatexBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=0)
    tex: str = Field(min_length=1, max_length=TEX_MAX)


async def _current(conn: Any, user: UUID, document_id: UUID, version: int | None = None) -> Any:
    stored = await documents.get(conn, user, document_id, version)
    if stored is None:
        raise ApiError(404, "not_found", "no such document or version")
    return stored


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


@router.get("/{document_id}")
async def get_document(
    document_id: UUID, user: CurrentUser, conn: Db, storage: StorageDep, version: int | None = None
) -> dict[str, Any]:
    stored = await _current(conn, user, document_id, version)
    pdf_url = (
        await asyncio.to_thread(storage.signed_url, "outputs", stored.pdf_path)
        if stored.pdf_path else None
    )  # fmt: skip
    return {**stored.version.model_dump(mode="json"), "pdf_url": pdf_url,
            "layout_map": stored.layout_map, "tex_line_map": stored.tex_line_map,
            "compile_status": stored.compile_status}  # fmt: skip


@router.patch("/{document_id}")
async def patch_document(
    document_id: UUID, body: PatchBody, user: CurrentUser, conn: Db
) -> dict[str, int]:
    stored = await _current(conn, user, document_id, body.base_version)
    base: DocumentVersion = stored.version
    adapter = adapter_for(base)
    try:
        new = apply_studio_ops(base, body.ops, parse_tex=adapter.parse_tex)
    except InvalidOp as exc:
        detail = {"index": exc.index, "reason": str(exc.rule)} if exc.index is not None else {}
        raise ApiError(400, "invalid_op", str(exc), detail) from exc  # type: ignore[arg-type]
    except TexParseError as exc:
        raise ApiError(400, "latex_parse_error", exc.message,
                       {"line": exc.line, "col": exc.col}) from exc  # fmt: skip
    return {"version": await _save(conn, user, new)}


@router.get("/{document_id}/latex")
async def get_latex(
    document_id: UUID, user: CurrentUser, conn: Db, version: int | None = None
) -> dict[str, Any]:
    base: DocumentVersion = (await _current(conn, user, document_id, version)).version
    rendered = adapter_for(base).render(base.tree, base.style)
    return {"tex": rendered.tex, "line_map": rendered.line_map}


@router.put("/{document_id}/latex")
async def put_latex(
    document_id: UUID, body: LatexBody, user: CurrentUser, conn: Db
) -> dict[str, Any]:
    base: DocumentVersion = (await _current(conn, user, document_id, body.base_version)).version
    adapter = adapter_for(base)
    try:
        parsed = adapter.parse(body.tex, base)
    except TexParseError as exc:
        raise ApiError(400, "latex_parse_error", exc.message,
                       {"line": exc.line, "col": exc.col}) from exc  # fmt: skip
    new = base.model_copy(update={
        "version": base.version + 1, "parent_version": base.version, "tree": parsed.tree,
        "style": parsed.style, "created_by": "studio",
        "changes": [c.model_copy(update={"status": "accepted"}) if c.status == "pending" else c
                    for c in base.changes],
    })  # fmt: skip
    new = DocumentVersion.model_validate(new.model_dump(mode="json"))
    return {"version": await _save(conn, user, new), "raw_nodes": parsed.raw_nodes}

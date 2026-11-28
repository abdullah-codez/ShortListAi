"""What the routes do beyond HTTP: validate uploads, render and queue compiles (API.md).

The API renders (it may import adapters, D-34) and the compile worker compiles (D-54).
"""

import hashlib
import io
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pypdfium2 as pdfium
from psycopg import AsyncConnection

from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.api.errors import ApiError
from shortlist.docmodel.models import DocumentVersion
from shortlist.store import jobs
from shortlist.store.payloads import CompilePayload

MAX_UPLOAD_PAGES = 10  # SECURITY.md → Uploads: more than 10 pages is refused
ADAPTERS = {"jakes": JakesAdapter()}


@dataclass(frozen=True)
class CheckedUpload:
    data: bytes
    sha256: str
    pages: int


def check_upload(data: bytes, *, limit_bytes: int) -> CheckedUpload:
    """All upload validation, before anything is stored or charged (SECURITY.md, v1 bug S4)."""
    if not data:
        raise ApiError(400, "invalid_input", "the file is empty")
    if len(data) > limit_bytes:
        raise ApiError(413, "file_too_large", f"the file is larger than {limit_bytes // 2**20} MB")
    if not data.startswith(b"%PDF-"):
        raise ApiError(415, "unsupported_file_type", "upload a PDF")
    try:
        doc = pdfium.PdfDocument(io.BytesIO(data))
    except pdfium.PdfiumError as exc:  # broken, or password-protected
        raise ApiError(400, "invalid_input", "the PDF can't be opened (is it encrypted?)") from exc
    try:
        pages = len(doc)
    finally:
        doc.close()
    if pages > MAX_UPLOAD_PAGES:
        raise ApiError(400, "invalid_input", f"the PDF has {pages} pages (max {MAX_UPLOAD_PAGES})")
    return CheckedUpload(data, hashlib.sha256(data).hexdigest(), pages)


def adapter_for(version: DocumentVersion) -> Any:
    adapter = ADAPTERS.get(version.style.adapter)
    if adapter is None:
        raise ApiError(422, "replica_unsupported", f"no adapter {version.style.adapter!r} yet")
    return adapter


async def queue_compile(conn: AsyncConnection, user_id: UUID, version: DocumentVersion) -> int:
    """Render the version and queue its compile (the worker never needs the document tables)."""
    adapter = adapter_for(version)
    rendered = adapter.render(version.tree, version.style)
    fonts = sorted({f.family for f in (version.style.fonts.body, version.style.fonts.heading,
                                       version.style.fonts.name)})  # fmt: skip
    payload = CompilePayload(
        user_id=user_id, document_id=version.document_id, version=version.version,
        tex=rendered.tex, fonts=fonts, spans=rendered.spans,
    )  # fmt: skip
    return await jobs.enqueue(conn, "compile", payload.model_dump(mode="json"))

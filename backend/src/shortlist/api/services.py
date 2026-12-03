"""What the routes do beyond HTTP: validate uploads, render and queue compiles (API.md).

Rendering lives in `shortlist/rendering.py`; this maps its errors to API.md codes.
"""

import hashlib
import io
import threading
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pypdfium2 as pdfium
from psycopg import AsyncConnection

from shortlist import rendering
from shortlist.adapters.base import UnsupportedStyle
from shortlist.api.errors import ApiError
from shortlist.docmodel.models import DocumentVersion

_PDFIUM = threading.Lock()
MAX_UPLOAD_PAGES = 10  # SECURITY.md → Uploads: more than 10 pages is refused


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
    with _PDFIUM:  # pdfium isn't thread-safe; this runs in a worker thread
        return _check_pdf(data)


def _check_pdf(data: bytes) -> CheckedUpload:
    try:
        doc = pdfium.PdfDocument(io.BytesIO(data))
    except pdfium.PdfiumError as exc:  # broken, or password-protected
        raise ApiError(400, "invalid_input", "the PDF can't be opened (is it encrypted?)") from exc
    try:
        pages = len(doc)
        encrypted = pdfium.raw.FPDF_GetSecurityHandlerRevision(doc.raw) != -1
    finally:
        doc.close()
    if encrypted:  # SECURITY.md: reject encrypted PDFs (an owner password alone still opens)
        raise ApiError(400, "invalid_input", "the PDF is encrypted; upload an unprotected copy")
    if pages > MAX_UPLOAD_PAGES:
        raise ApiError(400, "invalid_input", f"the PDF has {pages} pages (max {MAX_UPLOAD_PAGES})")
    return CheckedUpload(data, hashlib.sha256(data).hexdigest(), pages)


def adapter_for(version: DocumentVersion) -> Any:
    try:
        return rendering.adapter_for(version)
    except rendering.NoAdapter as exc:
        raise ApiError(422, "replica_unsupported", f"no adapter {exc} yet") from exc


async def queue_compile(conn: AsyncConnection, user_id: UUID, version: DocumentVersion) -> int:
    adapter_for(version)
    try:
        return await rendering.queue_compile(conn, user_id, version)
    except UnsupportedStyle as exc:
        raise ApiError(422, "replica_unsupported", str(exc)) from exc

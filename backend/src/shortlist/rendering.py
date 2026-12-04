"""Render a document version and queue its compile. Shared by the API (studio edits) and the
job worker (ingest); the compile worker only compiles what it is given (D-54)."""

from uuid import UUID

from psycopg import AsyncConnection

from shortlist.adapters.generic.render import GenericAdapter
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.docmodel.models import DocumentVersion, StyleSpec
from shortlist.store import jobs
from shortlist.store.payloads import CompilePayload

JAKES = JakesAdapter()
GENERIC = GenericAdapter()
ADAPTERS: dict[str, JakesAdapter | GenericAdapter] = {"jakes": JAKES, "generic": GENERIC}


class NoAdapter(LookupError):
    """The version names an adapter that doesn't exist (yet)."""


def adapter_for(version: DocumentVersion) -> JakesAdapter | GenericAdapter:
    adapter = ADAPTERS.get(version.style.adapter)
    if adapter is None:
        raise NoAdapter(version.style.adapter)
    return adapter


def font_families(style: StyleSpec) -> list[str]:
    """The font families the compile needs: exactly those the adapters' `assets` bundle."""
    return sorted({ref.family for ref in (style.fonts.body, style.fonts.heading, style.fonts.name)})


async def queue_compile(conn: AsyncConnection, user_id: UUID, version: DocumentVersion) -> int:
    """Render the version (raises `UnsupportedStyle`/`NoAdapter`) and queue its compile."""
    rendered = adapter_for(version).render(version.tree, version.style)
    payload = CompilePayload(
        user_id=user_id, document_id=version.document_id, version=version.version,
        tex=rendered.tex, fonts=font_families(version.style), spans=rendered.spans,
    )  # fmt: skip
    return await jobs.enqueue(conn, "compile", payload.model_dump(mode="json"))

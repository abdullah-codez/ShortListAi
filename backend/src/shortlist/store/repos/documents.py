"""Documents and their versions (docs/DATA_MODEL.md). Every query filters by `user_id`
(versions through their document). A version's tree and style are validated by the docmodel
models when read (.claude/rules/database.md)."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from shortlist.docmodel.models import DocumentVersion


class VersionConflict(Exception):
    """The edit was made against a version that is no longer the latest (API.md: 409)."""

    def __init__(self, current: int | None) -> None:
        super().__init__(f"current version is {current}")
        self.current = current


@dataclass(frozen=True)
class StoredVersion:
    version: DocumentVersion
    pdf_path: str | None
    tex_path: str | None
    layout_map: Any
    tex_line_map: Any
    page_count: int | None
    compile_status: str
    compile_error: str | None


async def create(
    conn: AsyncConnection, *, user_id: UUID, document_id: UUID, resume_id: UUID, kind: str,
    run_id: UUID | None = None,
) -> None:  # fmt: skip
    await conn.execute(
        "insert into documents (id, user_id, resume_id, kind, run_id) values (%s, %s, %s, %s, %s)",
        (document_id, user_id, resume_id, kind, run_id),
    )


async def add_version(conn: AsyncConnection, user_id: UUID, version: DocumentVersion) -> None:
    """Insert a version and make it current. For a later version, the document's current version
    must still be its parent (optimistic concurrency); otherwise VersionConflict."""
    if version.parent_version is not None:
        row = await (
            await conn.execute(
                "update documents set current_version = %s"
                " where id = %s and user_id = %s and current_version = %s returning id",
                (version.version, version.document_id, user_id, version.parent_version),
            )
        ).fetchone()
        if row is None:
            now = await (
                await conn.execute(
                    "select current_version from documents where id = %s and user_id = %s",
                    (version.document_id, user_id),
                )
            ).fetchone()
            raise VersionConflict(int(now[0]) if now else None)
    data = version.model_dump(mode="json")
    await conn.execute(
        "insert into document_versions (document_id, version, parent_version, created_by, tree,"
        " style, changes) select %s, %s, %s, %s, %s, %s, %s"
        " where exists (select 1 from documents where id = %s and user_id = %s)",
        (version.document_id, version.version, version.parent_version, version.created_by,
         Jsonb(data["tree"]), Jsonb(data["style"]), Jsonb(data["changes"]),
         version.document_id, user_id),
    )  # fmt: skip


async def studio_versions_since(conn: AsyncConnection, user_id: UUID, seconds: int) -> int:
    """How many studio versions the user made recently (the mutation rate limit)."""
    row = await (
        await conn.execute(
            "select count(*) from document_versions v join documents d on d.id = v.document_id"
            " where d.user_id = %s and v.created_by = 'studio'"
            " and v.created_at > now() - make_interval(secs => %s)",
            (user_id, seconds),
        )
    ).fetchone()
    return int(row[0]) if row else 0


async def get(
    conn: AsyncConnection, user_id: UUID, document_id: UUID, version: int | None = None
) -> StoredVersion | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """
            select d.id as document_id, d.resume_id, d.kind, d.run_id, d.current_version,
                   v.version, v.parent_version, v.created_by, v.tree, v.style, v.changes,
                   v.pdf_path, v.tex_path, v.layout_map, v.tex_line_map, v.page_count,
                   v.compile_status, v.compile_error
            from documents d join document_versions v on v.document_id = d.id
            where d.id = %s and d.user_id = %s and v.version = coalesce(%s, d.current_version)
            """,
            (document_id, user_id, version),
        )
        row = await cur.fetchone()
    if row is None:
        return None
    doc = DocumentVersion.model_validate({
        "document_id": row["document_id"], "resume_id": row["resume_id"], "kind": row["kind"],
        "version": row["version"], "parent_version": row["parent_version"],
        "tree": row["tree"], "style": row["style"], "created_by": row["created_by"],
        "run_id": row["run_id"], "changes": row["changes"],
    })  # fmt: skip
    return StoredVersion(
        doc, row["pdf_path"], row["tex_path"], row["layout_map"], row["tex_line_map"],
        row["page_count"], row["compile_status"], row["compile_error"],
    )  # fmt: skip


async def set_compile_result(
    conn: AsyncConnection, *, user_id: UUID, document_id: UUID, version: int, ok: bool,
    pdf_path: str | None = None, tex_path: str | None = None, layout_map: Any = None,
    tex_line_map: Any = None, page_count: int | None = None, error: str | None = None,
) -> None:  # fmt: skip
    """Record a compile's outcome on its version (the compile worker calls this)."""
    await conn.execute(
        """
        update document_versions v set compile_status = %s, pdf_path = %s, tex_path = %s,
               layout_map = %s, tex_line_map = %s, page_count = %s, compile_error = %s
        from documents d
        where v.document_id = d.id and d.id = %s and d.user_id = %s and v.version = %s
        """,
        ("ok" if ok else "failed", pdf_path, tex_path,
         Jsonb(layout_map) if layout_map is not None else None,
         Jsonb(tex_line_map) if tex_line_map is not None else None, page_count, error,
         document_id, user_id, version),
    )  # fmt: skip


async def list_for(conn: AsyncConnection, user_id: UUID) -> list[dict[str, Any]]:
    """The user's documents, newest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "select id, resume_id, kind, run_id, current_version, created_at from documents"
            " where user_id = %s order by created_at desc limit 100",
            (user_id,),
        )
        return [
            {"id": str(r["id"]), "resume_id": str(r["resume_id"]), "kind": r["kind"],
             "run_id": str(r["run_id"]) if r["run_id"] else None,
             "current_version": r["current_version"], "created_at": r["created_at"].isoformat()}
            for r in await cur.fetchall()
        ]  # fmt: skip

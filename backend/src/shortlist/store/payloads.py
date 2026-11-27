"""Job payload models. The API enqueues them and the workers read them, and the API may not
import the workers, so the shapes live here (store)."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

TEX_MAX = 500_000  # characters; a resume's LaTeX is tens of kilobytes
NodeId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.\-]+$", max_length=64)]
FontId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9\-]*$", max_length=64)]


class Box(BaseModel):
    """A node's box on one page, in PDF points with the origin top-left (STUDIO.md)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    p: int  # 0-based page
    x0: float
    y0: float
    x1: float
    y1: float


class PageSize(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    w: float
    h: float


class LayoutMap(BaseModel):
    """A compile's layout map (STUDIO.md → Preview and layout map, D-56): node id -> boxes. The
    worker builds it (compile/layout.py); the API serves it, so the shape lives here."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int
    pages: list[PageSize]
    nodes: dict[str, list[Box]]


class CompilePayload(BaseModel):
    """`jobs(kind='compile')`: compile one rendered document version."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: UUID
    document_id: UUID
    version: Annotated[int, Field(ge=0)]
    tex: Annotated[str, StringConstraints(min_length=1, max_length=TEX_MAX)]
    fonts: Annotated[list[FontId], Field(min_length=1, max_length=8)]  # catalogue family ids
    # one-line node id -> content columns on its marker line (RenderedTex.spans, D-56)
    spans: Annotated[dict[NodeId, tuple[int, int]], Field(max_length=2000)] = {}

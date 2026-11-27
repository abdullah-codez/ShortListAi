"""Request and response bodies for the HTTP API (docs/API.md). Exported by `make types`."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from shortlist.docmodel.models import StudioOp


class DocumentPatch(BaseModel):
    """`PATCH /documents/{id}`: studio ops applied on top of `base_version`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_version: Annotated[int, Field(ge=0)]
    ops: Annotated[list[StudioOp], Field(min_length=1)]

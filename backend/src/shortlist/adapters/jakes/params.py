"""`adapter_params` for the Jake's adapter (D-53)."""

from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import EntryRow, Slot

EntryLayout = Literal["subheading", "project"]


class RowParams(Protocol):
    """What the shared body renderer reads from an adapter's params (Jake's and the generic one)."""

    @property
    def entry_rows(self) -> dict[SectionType, list[EntryRow]]: ...

    @property
    def layouts(self) -> dict[SectionType, EntryLayout]: ...


def _rows(
    left1: list[str], right1: list[str], left2: list[str], right2: list[str]
) -> list[EntryRow]:
    return [
        EntryRow(
            left=Slot.model_validate({"fields": left1}),
            right=Slot.model_validate({"fields": right1}),
        ),
        EntryRow(
            left=Slot.model_validate({"fields": left2}),
            right=Slot.model_validate({"fields": right2}),
        ),
    ]


def _default_rows() -> dict[SectionType, list[EntryRow]]:
    # Jake's sample: education leads with the school; projects are one row.
    return {
        "education": _rows(["org"], ["location"], ["title"], ["dates"]),
        "projects": [
            EntryRow(
                left=Slot.model_validate({"fields": ["title", "items"], "separator": " | "}),
                right=Slot.model_validate({"fields": ["dates"]}),
            )
        ],
    }


def _default_layouts() -> dict[SectionType, EntryLayout]:
    return {"projects": "project"}


class JakesParams(BaseModel):
    """Template knobs that StyleSpec doesn't cover.

    `entry_rows` overrides `StyleSpec.entry_rows` per section type: Jake's sample puts the school
    first in education but the job title first in experience. `layouts` picks the heading macro
    (`subheading`: bold/italic rows, `project`: one `\\small` row with a bold title and italic
    tech list). `subheading_width` is the heading table's width as a fraction of `\\textwidth`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    entry_rows: dict[SectionType, Annotated[list[EntryRow], Field(min_length=1, max_length=3)]] = (
        Field(default_factory=_default_rows)
    )
    layouts: dict[SectionType, EntryLayout] = Field(default_factory=_default_layouts)
    subheading_width: Annotated[float, Field(ge=0.8, le=1.0)] = 0.97

    @model_validator(mode="after")
    def _project_rows(self) -> "JakesParams":
        for section_type, layout in self.layouts.items():
            rows = self.entry_rows.get(section_type, [])
            if layout == "project" and len(rows) > 1:
                raise ValueError(f"{section_type}: a project layout has exactly one row")
        return self

"""`adapter_params` for the generic adapter (D-63).

By default every section uses `StyleSpec.entry_rows`. `entry_rows` overrides them per section type
(an education entry that leads with the school), as in Jake's. `layouts` is accepted and ignored
so one parser serves both adapters: the generic class styles each cell from its slot, so there is
no separate project layout. Overrides carry no styling (a validator rejects it).
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from shortlist.adapters.jakes.params import EntryLayout, JakesParams
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import EntryRow, Slot, StyleSpec


class GenericParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entry_rows: dict[SectionType, list[EntryRow]] = Field(default_factory=dict)
    layouts: dict[SectionType, EntryLayout] = Field(default_factory=dict)
    # Contacts on each header line, as the original set them. Used only while it still adds up to
    # the header's contacts; an edited header falls back to `style.header.contact_lines`.
    header_lines: list[Annotated[int, Field(ge=1, le=20)]] = Field(
        default_factory=list, max_length=6
    )

    @model_validator(mode="after")
    def _plain_overrides(self) -> "GenericParams":
        """The class styles cells from `style.entry_rows` only (D-63), so a per-section override
        that carries its own bold, italic, small caps or size would be silently ignored."""
        for section_type, rows in self.entry_rows.items():
            for row in rows:
                for slot in (row.left, row.right):
                    if slot and (slot.bold or slot.italic or slot.smallcaps or slot.size_pt):
                        raise ValueError(
                            f"{section_type}: an entry_rows override sets which fields a row "
                            "shows; its styling comes from style.entry_rows"
                        )
        return self


def _plain(slot: Slot | None) -> Slot | None:
    return None if slot is None else Slot(fields=slot.fields, separator=slot.separator)


def layout_of(style: StyleSpec) -> dict[str, JsonValue]:
    """The generic `adapter_params` that keep `style`'s arrangement of content: which fields each
    section type's entry rows show, and the header's line breaks. A template switch keeps these
    (the arrangement is the user's content layout) and takes everything about the look from the
    template. Styling on the rows is dropped: the template's cells style them (D-63, D-83)."""
    if style.adapter == "jakes":
        jakes = JakesParams.model_validate(style.adapter_params)
        rows, header = jakes.entry_rows, []
    elif style.adapter == "generic":
        generic = GenericParams.model_validate(style.adapter_params)
        rows, header = generic.entry_rows, generic.header_lines
    else:
        return {}
    plain = {
        kind: [EntryRow(left=Slot(fields=r.left.fields, separator=r.left.separator),
                        right=_plain(r.right)) for r in kept]
        for kind, kept in rows.items()
    }  # fmt: skip
    params = GenericParams(entry_rows=plain, header_lines=header)
    return params.model_dump(mode="json", exclude_defaults=True)

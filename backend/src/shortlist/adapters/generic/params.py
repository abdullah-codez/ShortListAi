"""`adapter_params` for the generic adapter (D-63).

By default every section uses `StyleSpec.entry_rows`. `entry_rows` overrides them per section type
(an education entry that leads with the school), as in Jake's. `layouts` is accepted and ignored
so one parser serves both adapters: the generic class styles each cell from its slot, so there is
no separate project layout.
"""

from pydantic import BaseModel, ConfigDict, Field

from shortlist.adapters.jakes.params import EntryLayout
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import EntryRow


class GenericParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entry_rows: dict[SectionType, list[EntryRow]] = Field(default_factory=dict)
    layouts: dict[SectionType, EntryLayout] = Field(default_factory=dict)

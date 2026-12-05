"""The text colours a user may give a run (DOCUMENT_MODEL.md → Content tree). A fixed palette,
not a free picker: resumes stay readable and the LaTeX stays predictable. Adapters define only
the colours a document uses, as `slc<name>`."""

from typing import Literal

PaletteColor = Literal["gray", "navy", "blue", "teal", "green", "maroon", "purple", "subtitle"]

PALETTE: dict[str, str] = {
    "gray": "#4B5563",
    "navy": "#1F3A68",
    "blue": "#1D4ED8",
    "teal": "#0F766E",
    "green": "#15803D",
    "maroon": "#9F1239",
    "purple": "#6D28D9",
    "subtitle": "#666666",  # the light gray of a Google Docs subtitle; offered as a text style
}

"""What the replica engine knows about a PDF: pages, glyphs, lines, spans, rules, links (D-58).

`replica/pdfread.py` builds it from an upload (`read_pdf`); Tier A adapters read it to fingerprint
and extract their own template (DOCUMENT_MODEL.md -> Adapters). Adapters may import only
`docmodel`, so the models live here. Coordinates are PDF points, origin top-left.
"""

import itertools
from typing import Literal

from pydantic import BaseModel, ConfigDict

# A word space is inferred where the gap between two glyphs exceeds this share of the font size
# (plus the run's tracking). Measured on Tectonic output: gaps inside words are at most 0.08 em,
# word spaces at least 0.33 em.
WORD_GAP_EM = 0.12


class Char(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    font: str  # subset prefix stripped
    size: float
    x0: float
    x1: float
    top: float
    bottom: float
    baseline: float  # from the top of the page
    color: tuple[float, ...] | None


class Span(BaseModel):
    """A run of one font, size and colour on one line."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    font: str
    size: float
    bold: bool
    italic: bool
    color: tuple[float, ...] | None
    x0: float
    x1: float
    top: float
    bottom: float


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    spans: list[Span]
    baseline: float
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def text(self) -> str:
        """The spans' text, with a space only where there is a visible gap between spans (a bold
        label and the colon after it touch)."""
        out = self.spans[0].text if self.spans else ""
        for a, b in itertools.pairwise(self.spans):
            out += (" " if b.x0 - a.x1 > WORD_GAP_EM * b.size else "") + b.text
        return out


class Graphic(BaseModel):
    """A drawn line or rectangle: section rules, underlines, boxes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["line", "rect"]
    x0: float
    x1: float
    top: float
    bottom: float
    weight: float  # stroke width for a line, the shorter side for a rect


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    uri: str
    x0: float
    x1: float
    top: float
    bottom: float


class ImageBox(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    x0: float
    x1: float
    top: float
    bottom: float


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    number: int  # 0-based
    width: float
    height: float
    chars: list[Char]
    lines: list[Line]
    graphics: list[Graphic]
    links: list[Link]
    images: list[ImageBox]
    rotated_glyphs: int = 0  # glyphs not set horizontally (left out of `lines`)
    unreadable_glyphs: int = 0  # glyphs with no text mapping, `(cid:N)`, in a text font
    icon_glyphs: int = 0  # unmapped glyphs of icon fonts (decorative, no text; left out of `lines`)


class PdfMeta(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    producer: str | None
    creator: str | None
    pages: int


class PageModel(BaseModel):
    """What the replica engine knows about an uploaded PDF (REPLICA_ENGINE.md §1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pages: list[Page]
    meta: PdfMeta

    @property
    def text(self) -> str:
        return "\n".join(line.text for page in self.pages for line in page.lines)

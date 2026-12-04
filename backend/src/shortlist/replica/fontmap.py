"""Mapping the fonts of a PDF to bundled families (docs/REPLICA_ENGINE.md §5; M2-T5).

`map_font` asks the catalogue (`fonts.yaml`, the only place font knowledge lives) for an `exact` or
`metric` family. A font with no mapping, or a weight or width variant the bundle can't draw (Light,
Narrow, Black), gets the closest family of the same class and is marked `closest`. Every `closest`
choice, and every metric one, is returned as a `Substitution` for the review screen: a replica must
never swap a font without saying so.
"""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.fonts import FontFamily, catalogue
from shortlist.docmodel.models import FontRef

FontClass = Literal["serif", "sans", "mono"]

# Name hints for the class of a font nobody mapped. Checked in this order, case-insensitive.
_MONO = re.compile(r"mono|courier|consolas|menlo|monaco|typewriter|code|terminal", re.I)
_SANS_WORD = re.compile(r"sans|gothic", re.I)
_SERIF_WORD = re.compile(r"serif|slab", re.I)
_SANS = re.compile(
    r"sans|arial|helvet|calibri|verdana|tahoma|segoe|roboto|open|lato|gothic|univers|futura|"
    r"trebuchet|montserrat|inter|poppins|raleway|nunito|ubuntu|fira|source|avenir|proxima|"
    r"myriad|frutiger|optima|dejavusans|noto",
    re.I,
)
_SERIF = re.compile(
    r"serif|times|georgia|garamond|palatino|book|century|cambria|charter|minion|baskerville|"
    r"caslon|didot|roman|bembo|utopia|libertin|computer ?modern|lmroman",
    re.I,
)
# Weight and width variants the bundle has no face for. `Bold` and `Italic` are styles, not these.
_VARIANT = re.compile(
    r"light|thin|ultralight|extralight|narrow|condensed|\bcond\b|compressed|extended|wide|black|"
    r"heavy|medium|semi|demi|extra|ultra|book",
    re.I,
)
_SUBSET_TAG = re.compile(r"^[A-Z]{6}\+")
_STYLE_SUFFIX = re.compile(r"[-,].*$")

# When nothing says what a font is, a sans resume font is the likelier one; each default is the
# bundled family whose widths sit nearest the common faces of its class (chosen by eye on the
# bundle, 2026-12-04, and flagged `closest` to the user whatever the choice).
DEFAULT_FAMILY: dict[FontClass, str] = {
    "serif": "xcharter",
    "sans": "source-sans-3",
    "mono": "liberation-mono",
}
DEFAULT_CLASS: FontClass = "sans"


class Substitution(BaseModel):
    """A font the replica draws differently from the original, for the user to see."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    original: str
    family: str  # the bundled family id used instead
    match: Literal["metric", "closest"]
    reason: str


@dataclass(frozen=True)
class FontChoice:
    ref: FontRef
    family: FontFamily
    substitution: Substitution | None  # None for an exact match


def base_font_name(pdf_font: str) -> str:
    """The font name without its subset tag: `ABCDEF+Arial-BoldMT` -> `Arial-BoldMT`."""
    return _SUBSET_TAG.sub("", pdf_font.strip())


def family_name(pdf_font: str) -> str:
    """The font's family as the user knows it: `Arial-BoldMT` -> `Arial`."""
    return _STYLE_SUFFIX.sub("", base_font_name(pdf_font))


def guess_class(pdf_font: str) -> FontClass:
    name = base_font_name(pdf_font)
    # An explicit word beats a family guess: `Noto Serif` is serif though `noto` is a sans hint.
    for pattern, kind in (
        (_MONO, "mono"), (_SANS_WORD, "sans"), (_SERIF_WORD, "serif"), (_SANS, "sans"),
        (_SERIF, "serif"),
    ):  # fmt: skip
        if pattern.search(name):
            return kind  # type: ignore[return-value]
    return DEFAULT_CLASS


def map_font(pdf_font: str) -> FontChoice:
    """The bundled family for `pdf_font` and how it was chosen."""
    cat = catalogue()
    original = base_font_name(pdf_font)
    found = cat.match(pdf_font)
    variant = _VARIANT.search(original)
    if found is not None and variant is None:
        family, kind = found
        ref = FontRef(family=family.id, original_name=original, match=kind)
        if kind == "exact":
            return FontChoice(ref, family, None)
        sub = Substitution(
            original=family_name(pdf_font), family=family.id, match="metric",
            reason=f"{family.name} has the same widths as the original font",
        )  # fmt: skip
        return FontChoice(ref, family, sub)
    if found is not None and variant is not None:
        family = found[0]
        reason = (
            f"the original is a {variant.group(0).lower()} variant; the bundle has only regular"
        )
    else:
        family = cat.get(DEFAULT_FAMILY[guess_class(pdf_font)])
        reason = f"no bundled font matches; {family.name} is the closest {family.class_}"
    ref = FontRef(family=family.id, original_name=original, match="closest")
    return FontChoice(ref, family, Substitution(
        original=family_name(pdf_font), family=family.id, match="closest", reason=reason
    ))  # fmt: skip

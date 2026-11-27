"""Font-name helpers for reading PDFs (docs/REPLICA_ENGINE.md §1).

A PDF names each font (`ABCDEF+LMRoman10-BoldItalic`); weight and slant are inferred from that
name with the lookup tables below. Computer Modern's Type 1 names encode them as letter codes
(`CMBX10` bold extended, `CMTI10` text italic), which are matched separately.
"""

import re

_SUBSET = re.compile(r"^[A-Z]{6}\+")
BOLD_MARKERS = ("Bold", "Semibold", "SemiBold", "Demi", "Black", "Heavy", "ExtraBold")
ITALIC_MARKERS = ("Italic", "Oblique", "Slanted", "Kursiv")
# `-It` / `-BoldIt` (Adobe and Source fonts) and Computer Modern's letter codes.
_ITALIC_SUFFIX = re.compile(r"(?:-|Bold|Semibold|Regular)It$|-It[A-Z]?")
_CM = re.compile(r"^(?:CM|LM|EC|T1)?(?P<code>[A-Z]+?)\d+$")
_CM_BOLD = ("BX", "B", "BXSL", "BXTI", "SSBX")
_CM_ITALIC = ("TI", "SL", "BXTI", "BXSL", "MI", "SSI", "ITT")


def base_name(fontname: str) -> str:
    """The font name without its subset prefix (`ABCDEF+`)."""
    return _SUBSET.sub("", fontname)


def is_bold(fontname: str) -> bool:
    name = base_name(fontname)
    if any(marker in name for marker in BOLD_MARKERS):
        return True
    m = _CM.match(name.upper()) if name.upper().startswith("CM") else None
    return bool(m and m.group("code") in _CM_BOLD)


def is_italic(fontname: str) -> bool:
    name = base_name(fontname)
    if any(marker in name for marker in ITALIC_MARKERS) or _ITALIC_SUFFIX.search(name):
        return True
    m = _CM.match(name.upper()) if name.upper().startswith("CM") else None
    return bool(m and m.group("code") in _CM_ITALIC)

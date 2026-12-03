"""Font-name helpers for reading PDFs (docs/REPLICA_ENGINE.md §1, D-57).

A PDF names each font (`ABCDEF+LMRoman10-BoldItalic`); weight and slant are inferred from that
name. Where the name has a style suffix (after the last `-` or `,`), only the suffix is read, so a
family name such as "Black Han Sans" or "Futura" isn't taken for a style. TeX's Type 1 fonts
encode style as letter codes instead: Computer Modern (`CMBX10` bold extended, `CMTI10` italic),
cm-super (`SFBX1000`, `SFTI1000`, `SFBI1000`) and URW's abbreviations (`NimbusRomNo9L-Medi`,
`-ReguItal`).
"""

import re

_SUBSET = re.compile(r"^[A-Z]{6}\+")
BOLD_MARKERS = ("Bold", "Semibold", "SemiBold", "Demi", "Black", "Heavy", "ExtraBold")
ITALIC_MARKERS = ("Italic", "Oblique", "Slanted", "Kursiv", "Ital")
_ITALIC_SUFFIX = re.compile(r"(?:^|Bold|Semibold|SemiBold|Regular|Light|Medium|Black|Bd)It$")
_BOLD_SUFFIX = re.compile(r"^(?:Bd|BdIt|Medi|MediItal)$")  # URW Medi = bold; Medium isn't
_TEX_CODE = re.compile(r"^(?:CM|SF|EC|TC)(?P<code>[A-Z]+?)\d+$")
_TEX_BOLD = ("BX", "B", "BXSL", "BXTI", "SSBX", "BI", "BL", "BXCC")
_TEX_ITALIC = ("TI", "SL", "BXTI", "BXSL", "MI", "SSI", "ITT", "BI", "BL", "SI")


# Icon fonts (the phone, envelope and LinkedIn marks in a contact line). Their glyphs have no text
# mapping, but they carry no text either: nothing is lost when a replica leaves them out (M2-T1).
_ICON_FONT = re.compile(
    r"^(?:font-?awesome|fa-?(?:brands|solid|regular)|material-?(?:icons|symbols)|ionicons|"
    r"octicons|fontello|glyphicons|academicons|simple-?icons|bootstrap-?icons|icomoon|"
    r"devicons|linea(?![a-z])|typicons|entypo|elusive)",
    re.IGNORECASE,
)


def is_icon_font(fontname: str) -> bool:
    """Whether the font is a decorative icon font, from its name."""
    return bool(_ICON_FONT.match(base_name(fontname)))


def base_name(fontname: str) -> str:
    """The font name without its subset prefix (`ABCDEF+`)."""
    return _SUBSET.sub("", fontname)


def _parts(fontname: str) -> tuple[str, str | None]:
    """(family, style suffix or None)."""
    name = base_name(fontname)
    for sep in ("-", ","):
        if sep in name:
            family, _, suffix = name.rpartition(sep)
            return family, suffix
    return name, None


def _tex_code(fontname: str) -> str | None:
    m = _TEX_CODE.match(base_name(fontname).upper())
    return m.group("code") if m else None


def is_bold(fontname: str) -> bool:
    code = _tex_code(fontname)
    if code is not None:
        return code in _TEX_BOLD
    family, suffix = _parts(fontname)
    if suffix is None:
        return any(m in family for m in BOLD_MARKERS)
    return any(m in suffix for m in BOLD_MARKERS) or bool(_BOLD_SUFFIX.match(suffix))


def is_italic(fontname: str) -> bool:
    code = _tex_code(fontname)
    if code is not None:
        return code in _TEX_ITALIC
    family, suffix = _parts(fontname)
    if suffix is None:
        return any(m in family for m in ITALIC_MARKERS)
    return any(m in suffix for m in ITALIC_MARKERS) or bool(_ITALIC_SUFFIX.search(suffix))

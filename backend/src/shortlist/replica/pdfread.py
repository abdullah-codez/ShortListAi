# Ported from v1 backend/agents/agent1_parser.py@v1-final
"""PDF reading helpers (docs/REPLICA_ENGINE.md §1).

This module holds the pieces ported from v1 `agents/agent1_parser.py` in M0-T3, and the
`PageModel` built around them in M1-T6 (`read_pdf`). Ported fixes (docs/MIGRATION_FROM_V1.md):

- F10: `fix_broken_ligatures` repairs only kerning splits ("V oice" → "Voice"). It no longer
  glues real text ("C Python", "John F Kennedy", "Plan B for").
- F8: headings outside the main section types (Volunteer Work, Interests, …) still get a section
  type and are never merged into the previous section.

The F9 test (short list items such as "Chess" survive) lands with line extraction in M1-T6
(D-42).
"""

import io
import itertools
import re
from collections.abc import Mapping
from typing import Any, Literal

import pdfplumber
from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.kinds import SectionType
from shortlist.replica.fonts import base_name, is_bold, is_italic

# Short standalone words that legitimately follow a single capital letter
# ("Plan B for growth", "Vitamin C and", "Type T is"). They are never glued on.
_LIGATURE_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "in",
        "into", "is", "it", "of", "on", "or", "over", "the", "to", "via", "was",
        "were", "with", "vs", "plus", "then", "than", "that", "this", "using",
    }
)  # fmt: skip
# Kerning splits happen after capitals with a large overhang, and the continuation is lowercase.
_KERNING_SPLIT = re.compile(r"(?<![\w.])([FLPTVWY]) ([a-z]{2,})\b")


def fix_broken_ligatures(text: str) -> str:
    """Rejoin words that PDF kerning split after a capital ("T ools" → "Tools")."""

    def join(m: re.Match[str]) -> str:
        if m.group(2) in _LIGATURE_STOPWORDS:
            return m.group(0)
        return m.group(1) + m.group(2)

    return _KERNING_SPLIT.sub(join, text)


_SYNONYMS: Mapping[SectionType, tuple[str, ...]] = {
    "summary": (
        "summary", "executive summary", "professional summary", "objective", "about me",
        "profile", "personal profile",
    ),
    "skills": (
        "skills", "technical skills", "technical strengths", "skills & abilities",
        "technical competencies", "core competencies", "technologies", "skills & development",
        "technical expertise", "technical proficiencies", "tools & technologies",
        "languages & technologies",
    ),
    "experience": (
        "experience", "experiences", "work experience", "work experiences", "employment history",
        "work history", "professional experience", "professional experiences",
        "volunteering experience", "volunteer experience", "relevant experience",
        "career history", "professional background", "research experience", "internships",
        "internship experience", "industry experience",
    ),
    "projects": (
        "projects", "personal projects", "technical projects", "key projects",
        "academic projects", "selected projects",
    ),
    "education": (
        "education", "academic background", "education & training", "academic qualifications",
        "qualifications", "educational background",
    ),
    "certifications": (
        "certifications", "licenses & certifications", "certificates", "accreditations",
        "courses & certifications",
    ),
    "publications": (
        "publications", "selected publications", "papers", "research papers",
        "conference proceedings", "journal publications", "patents", "patents & publications",
    ),
    "awards": (
        "awards", "honors", "honors & awards", "awards & achievements", "selected achievements",
        "achievements", "accolades", "scholarships", "awards & honors",
    ),
    "leadership": (
        "leadership", "volunteering", "volunteer work", "volunteer",
        "leadership & volunteering", "volunteering & leadership", "extracurricular",
        "extracurricular activities", "leadership & interpersonal skills",
        "community involvement", "activities",
    ),
    "custom": (
        # v1's custom-section headings (F8).
        "interests", "hobbies", "hobbies & interests", "interests & hobbies",
        "languages spoken", "spoken languages", "additional information", "references",
        "research", "research interests", "talks", "speaking", "presentations", "conferences",
        "memberships", "professional memberships", "affiliations", "professional affiliations",
        "open source", "open source contributions", "teaching", "teaching experience",
        "military service", "training", "workshops",
        # Coursework has no section type of its own (D-40).
        "relevant coursework", "coursework", "relevant courses", "courses",
        "academic coursework",
    ),
}  # fmt: skip

_DASHES = chr(0x2014) + chr(0x2013)  # em dash, en dash
# bullet, triangle bullet, black/white squares and circles, right-pointing pointers
_BULLETS = "".join(chr(c) for c in (0x2022, 0x2023, 0x25AA, 0x25A0, 0x25A1, 0x25CF, 0x25CB,
                                    0x25BA, 0x25B8, 0x27A4, 0x2219, 0x00B7))  # fmt: skip
_TRAILING_DECORATION = re.compile(rf"[\s_{_DASHES}\-=~*#:]+$")
_LEADING_DECORATION = re.compile(rf"^[\s{_BULLETS}{_DASHES}\-*>]+")
_LEADING_NUMBERING = re.compile(r"^(?:#+\s*|\d+[.)]\s*|[ivxlc]+[.)]\s+|[IVXLC]+[.)]\s+)")
_CONTINUED = re.compile(r"\s*\((?:cont(?:inued|'d|\.)?|contd\.?)\)\s*$", re.I)
_SPACES = re.compile(r"\s+")
_WORD_BREAK = re.compile(r"\s{2,}")


def _unspace_letters(text: str) -> str:
    """ "E X P E R I E N C E" -> "EXPERIENCE"; words separated by wider gaps stay apart."""
    groups = _WORD_BREAK.split(text.strip())
    if all(len(tok) == 1 for g in groups for tok in g.split()) and len(text.split()) > 2:
        return " ".join("".join(g.split()) for g in groups)
    return text


def normalize_heading(text: str) -> str:
    """Lowercase a heading and strip decoration, numbering (including roman numerals), leading
    bullets or dashes, "(cont.)", letter-spacing and `&`/`and` differences."""
    cleaned = _unspace_letters(text)
    cleaned = _CONTINUED.sub("", cleaned)
    cleaned = _TRAILING_DECORATION.sub("", cleaned.strip())
    cleaned = _LEADING_DECORATION.sub("", cleaned)
    cleaned = _LEADING_NUMBERING.sub("", cleaned).strip().lower()
    cleaned = cleaned.replace("&", " and ")
    return _SPACES.sub(" ", cleaned).strip()


def _build_table() -> dict[str, SectionType]:
    table: dict[str, SectionType] = {}
    for section_type, headings in _SYNONYMS.items():
        for heading in headings:
            key = normalize_heading(heading)
            if key in table:
                raise ValueError(f"heading {heading!r} listed under two section types")
            table[key] = section_type
    return table


HEADING_SYNONYMS: Mapping[str, SectionType] = _build_table()
# The same keys without spaces, for letter-spaced headings with no wider gap between words
# ("W O R K E X P E R I E N C E").
_COMPACT_SYNONYMS: Mapping[str, SectionType] = {
    k.replace(" ", ""): v for k, v in HEADING_SYNONYMS.items()
}


def section_type_for_heading(text: str) -> SectionType | None:
    """The section type a heading names, or None when the table doesn't know it.

    None doesn't mean "not a heading": layout features decide that (REPLICA_ENGINE.md §3), and
    an unknown heading becomes a `custom` section with its text kept as written.
    """
    key = normalize_heading(text)
    if key in HEADING_SYNONYMS:
        return HEADING_SYNONYMS[key]
    if " " not in key or all(len(t) == 1 for t in key.split()):
        return _COMPACT_SYNONYMS.get(key.replace(" ", ""))
    return None


# --------------------------------------------------------------------------- PageModel (M1-T6)

# A word space is inferred where the gap between two glyphs exceeds this share of the font size.
# Measured on Tectonic output: gaps inside words are at most 0.08 em, word spaces at least 0.33 em.
WORD_GAP_EM = 0.12
# A space whose gap is below this share of the font's own space width is a kerning split, not a
# word break ("T ools"), when the text rule agrees (F10, REPLICA_ENGINE.md §1). A real space
# ("T cells") is a full space wide.
KERNING_GAP_FRACTION = 0.7
# Gaps at least this wide (em) count when measuring a font's space: word spaces are 0.25-0.35 em
# in common fonts, and a kerning split mustn't shrink the measurement.
SPACE_MIN_EM = 0.25
FALLBACK_SPACE_EM = 0.33  # a font's space width when the page has no spaces to measure it by
LINE_TOLERANCE = (
    0.5  # chars on baselines closer than this times the page's median size share a line
)
SPAN_GAP_EM = 1.5  # a gap this wide (in em) ends a span: columns, right-aligned dates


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


class UnreadablePdf(ValueError):
    """The upload isn't a PDF pdfplumber can open."""


# cp1252 bytes 0x80-0x9F, mis-decoded as C1 controls by some producers. Positions cp1252 leaves
# undefined (0x81, 0x8D, 0x8F, 0x90, 0x9D) carry no text and are dropped.
_CP1252_C1 = {
    code: (bytes([code]).decode("cp1252") if code not in (0x81, 0x8D, 0x8F, 0x90, 0x9D) else "")
    for code in range(0x80, 0xA0)
}
_C1 = re.compile("[" + chr(0x80) + "-" + chr(0x9F) + "]")


def repair_cp1252(text: str) -> str:
    """Map C1 control characters back to the cp1252 characters they were meant to be (U+0085
    is an ellipsis, not a line break). `escape_latex` would refuse them otherwise."""
    return _C1.sub(lambda m: _CP1252_C1[ord(m.group(0))], text)


def _color(value: object) -> tuple[float, ...] | None:
    if isinstance(value, (list, tuple)) and all(isinstance(v, (int, float)) for v in value):
        return tuple(round(float(v), 4) for v in value)
    if isinstance(value, (int, float)):
        return (round(float(value), 4),)
    return None


def _char(raw: Mapping[str, Any], height: float) -> Char:
    matrix = raw.get("matrix") or (0, 0, 0, 0, 0, height - float(raw["bottom"]))
    return Char(
        text=repair_cp1252(str(raw["text"])),
        font=base_name(str(raw.get("fontname", ""))),
        size=round(float(raw["size"]), 3),
        x0=float(raw["x0"]), x1=float(raw["x1"]),
        top=float(raw["top"]), bottom=float(raw["bottom"]),
        baseline=round(height - float(matrix[5]), 3),
        color=_color(raw.get("non_stroking_color")),
    )  # fmt: skip


def _group_lines(chars: list[Char]) -> list[list[Char]]:
    """Chars grouped by baseline, top to bottom, each line left to right."""
    visible = [c for c in chars if c.text.strip()]
    if not visible:
        return []
    sizes = sorted(c.size for c in visible)
    tolerance = LINE_TOLERANCE * sizes[len(sizes) // 2]
    groups: list[list[Char]] = []
    for c in sorted(visible, key=lambda c: (c.baseline, c.x0)):
        if groups and c.baseline - groups[-1][0].baseline <= tolerance:
            groups[-1].append(c)
        else:
            groups.append([c])
    return [sorted(g, key=lambda c: c.x0) for g in groups]


def _space_widths(lines: list[list[Char]]) -> dict[str, float]:
    """Each font's measured word-space width as a share of its size (median of the gaps that are
    clearly spaces), so the kerning rule can compare a gap with that font's own space."""
    gaps: dict[str, list[float]] = {}
    for line in lines:
        for a, b in itertools.pairwise(line):
            gap = (b.x0 - a.x1) / max(b.size, 0.1)
            if SPACE_MIN_EM <= gap < SPAN_GAP_EM and a.font == b.font:
                gaps.setdefault(b.font, []).append(gap)
    return {font: sorted(g)[len(g) // 2] for font, g in gaps.items()}


def _is_kerning_split(left: str, right: str, gap_em: float, space_em: float) -> bool:
    """`left` + gap + `right` is one word split by kerning ("T" + "ools"), by the F10 text rule
    and the measured gap."""
    if not (len(left) == 1 and left in "FLPTVWY"):
        return False
    m = re.match(r"[a-z]{2,}", right)
    if not m or m.group(0) in _LIGATURE_STOPWORDS:
        return False
    return gap_em < KERNING_GAP_FRACTION * space_em


def _spans(line: list[Char], spaces: dict[str, float]) -> list[Span]:
    """A line's spans: split by font, size and colour, and at gaps wider than SPAN_GAP_EM."""
    runs: list[list[Char]] = []
    for c in line:
        prev = runs[-1][-1] if runs else None
        if (
            prev is None
            or (c.font, c.size, c.color) != (prev.font, prev.size, prev.color)
            or (c.x0 - prev.x1) > SPAN_GAP_EM * c.size
        ):
            runs.append([c])
        else:
            runs[-1].append(c)
    return [_span(run, spaces) for run in runs]


def _word_at(run: list[Char], i: int) -> str:
    """The word starting at `run[i]`: chars up to the next gap wider than a word space."""
    word = run[i].text
    for j in range(i + 1, len(run)):
        if (run[j].x0 - run[j - 1].x1) / max(run[j].size, 0.1) > WORD_GAP_EM:
            break
        word += run[j].text
    return word


def _span(run: list[Char], spaces: dict[str, float]) -> Span:
    words: list[str] = [run[0].text]
    for i in range(1, len(run)):
        a, b = run[i - 1], run[i]
        gap_em = (b.x0 - a.x1) / max(b.size, 0.1)
        if gap_em <= WORD_GAP_EM:
            words[-1] += b.text
            continue
        space = spaces.get(b.font, FALLBACK_SPACE_EM)
        rest = _word_at(run, i)
        if _is_kerning_split(words[-1], rest, gap_em, space):
            words[-1] += b.text
        else:
            words.append(b.text)
    first = run[0]
    return Span(
        text=" ".join(words), font=first.font, size=first.size,
        bold=is_bold(first.font), italic=is_italic(first.font), color=first.color,
        x0=min(c.x0 for c in run), x1=max(c.x1 for c in run),
        top=min(c.top for c in run), bottom=max(c.bottom for c in run),
    )  # fmt: skip


def _line(chars: list[Char], spaces: dict[str, float]) -> Line:
    return Line(
        spans=_spans(chars, spaces), baseline=chars[0].baseline,
        x0=min(c.x0 for c in chars), x1=max(c.x1 for c in chars),
        top=min(c.top for c in chars), bottom=max(c.bottom for c in chars),
    )  # fmt: skip


def _graphics(page: Any) -> list[Graphic]:
    out = [
        Graphic(kind="line", x0=float(g["x0"]), x1=float(g["x1"]), top=float(g["top"]),
                bottom=float(g["bottom"]), weight=float(g.get("linewidth") or 0))
        for g in page.lines
    ]  # fmt: skip
    out += [
        Graphic(kind="rect", x0=float(g["x0"]), x1=float(g["x1"]), top=float(g["top"]),
                bottom=float(g["bottom"]), weight=min(float(g["width"]), float(g["height"])))
        for g in page.rects
    ]  # fmt: skip
    return sorted(out, key=lambda g: (g.top, g.x0))


def _links(page: Any) -> list[Link]:
    out = []
    for h in page.hyperlinks:
        uri = h.get("uri")
        if isinstance(uri, bytes):
            uri = uri.decode("utf-8", "replace")
        if isinstance(uri, str) and uri:
            out.append(Link(uri=uri, x0=float(h["x0"]), x1=float(h["x1"]),
                            top=float(h["top"]), bottom=float(h["bottom"])))  # fmt: skip
    return out


def _meta_text(value: object) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return value if isinstance(value, str) else None


def read_pdf(data: bytes) -> PageModel:
    """Read an uploaded PDF into a `PageModel`. Raises `UnreadablePdf`."""
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:  # pdfminer raises many unrelated types for a broken file
        raise UnreadablePdf(f"not a readable PDF ({type(exc).__name__})") from exc
    with pdf:
        pages = []
        for number, page in enumerate(pdf.pages):
            height = float(page.height)
            chars = [_char(c, height) for c in page.chars]
            grouped = _group_lines(chars)
            spaces = _space_widths(grouped)
            pages.append(Page(
                number=number, width=float(page.width), height=height, chars=chars,
                lines=[_line(g, spaces) for g in grouped], graphics=_graphics(page),
                links=_links(page),
                images=[ImageBox(x0=float(i["x0"]), x1=float(i["x1"]), top=float(i["top"]),
                                 bottom=float(i["bottom"])) for i in page.images],
            ))  # fmt: skip
        meta = PdfMeta(
            producer=_meta_text(pdf.metadata.get("Producer")),
            creator=_meta_text(pdf.metadata.get("Creator")),
            pages=len(pages),
        )
    return PageModel(pages=pages, meta=meta)

"""Style extraction for Tier B (M2-T5; docs/REPLICA_ENGINE.md §4).

`extract_style(model, content)` measures a `StyleSpec` for the generic adapter from the page: page
size and margins, fonts (mapped through `fontmap`), sizes, the header, headings, entry rows (which
fields sit where, and how each is set), bullets, skills, links, spacing and colours. Everything is
a measurement of the original; nothing is chosen for looks. Values are first estimates: the
calibration loop (M2-T7) tunes spacing against the compiled replica.

What the bundle cannot draw is changed *and reported* (`notes`, and `substitutions` for fonts),
never silently: small caps in a family with none become capitals, a bold small-caps heading with
no bold small caps drops its bold. The result always validates as a `StyleSpec`.
"""

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from pydantic import BaseModel, ConfigDict

from shortlist.adapters.jakes import extract as jx
from shortlist.docmodel.fonts import catalogue
from shortlist.docmodel.models import StyleSpec
from shortlist.docmodel.pagemodel import Graphic, Line, Link, PageModel, Span
from shortlist.replica.content import (
    ContentResult,
    LineInfo,
    Role,
    bullet_lead,
    inspect_lines,
)
from shortlist.replica.errors import ReplicaUnsupported
from shortlist.replica.fontmap import FontChoice, Substitution, family_name, map_font

# Page sizes (pt) and how close a mediabox must be to count as one (REPLICA_ENGINE.md §4: 2 pt).
PAGE_SIZES = {"letter": (612.0, 792.0), "a4": (595.276, 841.89)}
PAGE_SNAP_PT = 2.0
# Thresholds below were chosen on the 20 synthetic items and the 24 consented real resumes on
# 2026-12-04 (M2-T5; round trips of both presets and a no-crash run on the real set) unless a spec
# section is named. Re-tune with the corpus, never inline.
MARGIN_MIN, MARGIN_MAX = 18.0, 72.0  # StyleSpec bounds
BASE_SIZE_MIN, BASE_SIZE_MAX = 8.0, 13.0
BULLET_SIZE_MIN, BULLET_SIZE_MAX = 6.0, 13.0  # BulletSpec.size_pt bounds
SLOT_SIZE_MIN, SLOT_SIZE_MAX = 6.0, 16.0  # Slot.size_pt bounds
RULE_WEIGHT_MIN, RULE_WEIGHT_MAX = 0.0, 3.0  # HeadingSpec.rule_weight_pt bounds
DEFAULT_RULE_WEIGHT_PT = 0.4  # a heading rule drawn as a hairline when none was measured
DEFAULT_BULLET_INDENT_PT = 10.0  # BulletSpec default, used when no bullet carried a glyph
BLACK = frozenset({"#000000", "#010101"})
SEPARATOR_MAX = 8  # HeaderSpec.contact_separator length bound
SUBSTITUTION_NAME_MAX = 80  # characters of a font name kept in a report (a PDF may carry any name)
MINOR_FONT_SHARE = 0.05  # a font family used for at least this share of the text is reported
SMALLCAPS_SIZE_RATIO = 0.9  # glyphs this much smaller than their line's tallest, in capitals
RULE_BEFORE_PT = -1.0  # a rule's edge may sit this far inside the line's box
UNDERLINE_WIDTH_SLACK_PT = 4.0  # an underline may exceed its link's width by this plus 2x
NAME_SIZE_MIN, NAME_SIZE_MAX = 10.0, 36.0
HEADING_SIZE_MIN, HEADING_SIZE_MAX = 8.0, 20.0
DEFAULT_BASE_SIZE = 10.5  # a resume with no body lines at all
SIZE_STEP = 0.5  # sizes are medians rounded to this (REPLICA_ENGINE.md §4)
LEADING = 1.2  # baseline distance of the generic class, times the size (D-63)
LINE_SPREAD_MIN, LINE_SPREAD_MAX = 0.8, 1.5
GAP_MAX = 24.0  # StyleSpec bound for section and heading spaces
ENTRY_GAP_MAX = 18.0
DEFAULT_SECTION_GAP_PT = 6.0  # SpacingSpec defaults, used when the page gave no sample to measure
DEFAULT_ENTRY_GAP_PT = 3.0
# What the generic class adds to a measured baseline gap with every spacing parameter at 0
# (rendered and measured on 2026-12-04: both presets, two synthetic trees). Subtracted so that
# `section_gap_pt` and `entry_gap_pt` come out as the values to render with, not the gaps seen.
SECTION_GAP_OFFSET_PT = 1.5
ENTRY_GAP_OFFSET_PT = 1.0
ITEM_SEP_MAX = 12.0
INDENT_MAX = 36.0
RULE_REACH_PT = 9.0  # a heading's rule starts within this distance of its text
RULE_MIN_PAGE_SHARE = 0.4  # a rule spans at least this share of the page width
RULE_MAX_WEIGHT = 3.0
LINK_SLACK_PT = 2.0  # a link's rectangle may sit this far off its text (pdfplumber rects)
UNDERLINE_REACH_PT = 3.0  # an underline sits this close under a link's text
BOLD_KEYWORD_SHARE = 0.20  # REPLICA_ENGINE.md §4: more than 20% of bullets hold a bold run
CASE_UPPER_SHARE = 0.8  # a heading is "in capitals" when this share of its letters are upper
NEXT_STEP_TOLERANCE = 0.5  # pt: a size differing from the base by less than this is the base
BODY_ROLES = frozenset({Role.BULLET, Role.BULLET_CONT, Role.PARAGRAPH, Role.SKILLS_ROW})
_ROUND, _DASH, _CIRCLE, _SQUARE = chr(0x2022), chr(0x2013), chr(0x25E6), chr(0x25AA)
# Bullet glyphs by what they look like; the style offers only these four (and "none").
BULLET_GLYPHS = {
    chr(0x2022): _ROUND, chr(0x2219): _ROUND, chr(0x00B7): _ROUND, chr(0x25CF): _ROUND, "*": _ROUND,
    chr(0x2013): _DASH, "-": _DASH, chr(0x2014): _DASH,
    chr(0x25E6): _CIRCLE, chr(0x25CB): _CIRCLE,
    chr(0x25AA): _SQUARE, chr(0x25A0): _SQUARE,
}  # fmt: skip
DEFAULT_GLYPH = _ROUND  # an unmapped glyph (a Symbol-font bullet) is drawn as a round bullet
SECTION_PRIORITY = ("experience", "projects", "education", "leadership", "awards", "certifications",
                    "publications", "summary", "custom", "skills")  # fmt: skip


class StyleResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    style: StyleSpec
    substitutions: list[Substitution]  # fonts drawn differently, for the user to see
    notes: list[str]  # what the bundle couldn't draw and what was done instead


@dataclass
class _L:
    info: LineInfo
    page: int
    line: Line
    glyph: str | None
    spans: list[Span]

    @property
    def role(self) -> Role:
        return self.info.role


def _median(values: Sequence[float], default: float) -> float:
    return float(statistics.median(values)) if values else default


def _low(values: Sequence[float], default: float) -> float:
    """The first quartile: gaps are only ever inflated (a page break, a wrapped line), so the low
    end is the robust estimate."""
    if not values:
        return default
    ordered = sorted(values)
    return ordered[(len(ordered) - 1) // 4]


def _step(value: float) -> float:
    return round(value / SIZE_STEP) * SIZE_STEP


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _hex(color: tuple[float, ...] | None) -> str:
    """`#rrggbb` for a PDF colour (grey, RGB or CMYK as fractions); black when unknown."""
    if not color:
        return "#000000"
    if len(color) == 1:
        rgb = (color[0],) * 3
    elif len(color) == 3:
        rgb = (color[0], color[1], color[2])
    elif len(color) == 4:
        c, m, y, k = color
        rgb = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    else:
        return "#000000"
    return "#" + "".join(f"{round(_clamp(v, 0.0, 1.0) * 255):02x}" for v in rgb)


def _is_black(hex_color: str) -> bool:
    return hex_color in BLACK


def _dominant_color(spans: Sequence[Span]) -> str:
    votes: Counter[str] = Counter()
    for s in spans:
        votes[_hex(s.color)] += len(s.text)
    return max(votes, key=lambda k: votes[k]) if votes else "#000000"


def _lines(model: PageModel, info: Sequence[LineInfo]) -> list[_L]:
    flat = [(p.number, ln) for p in model.pages for ln in p.lines if ln.text.strip()]
    out = []
    for (page, line), i in zip(flat, info, strict=True):
        glyph, spans = bullet_lead(line)
        out.append(_L(i, page, line, glyph, spans if spans else line.spans))
    return out


def _spans(lines: Sequence[_L]) -> list[Span]:
    return [s for ln in lines for s in ln.spans]


def _dominant_font(spans: Sequence[Span], default: str = "Helvetica") -> str:
    votes: Counter[str] = Counter()
    for s in spans:
        votes[s.font] += len(s.text)
    return max(votes, key=lambda k: votes[k]) if votes else default


def _page_size(model: PageModel, notes: list[str]) -> str:
    page = model.pages[0]
    best, gap = "letter", float("inf")
    for name, (w, h) in PAGE_SIZES.items():
        d = max(abs(page.width - w), abs(page.height - h))
        if d < gap:
            best, gap = name, d
    if gap > PAGE_SNAP_PT:
        notes.append(f"the page is {page.width:.0f} x {page.height:.0f} pt; drawn as {best}")
    return best


def _margins(model: PageModel, lines: Sequence[_L]) -> dict[str, float]:
    page = model.pages[0]
    left = min(ln.line.x0 for ln in lines)
    right = page.width - max(ln.line.x1 for ln in lines)
    first_with_text = min(ln.page for ln in lines)  # a blank first page has no top to measure
    top = min(ln.line.top for ln in lines if ln.page == first_with_text)
    last = model.pages[-1].number
    earlier = [ln.line.bottom for ln in lines if ln.page != last]
    # A one-page resume ends wherever its text does, which says nothing about the bottom margin
    # (a measured one would push text off the page): it borrows the top margin instead.
    bottom = page.height - max(earlier) if earlier else top
    return {
        "top": round(_clamp(top, MARGIN_MIN, MARGIN_MAX), 1),
        "bottom": round(_clamp(bottom, MARGIN_MIN, MARGIN_MAX), 1),
        "left": round(_clamp(left, MARGIN_MIN, MARGIN_MAX), 1),
        "right": round(_clamp(right, MARGIN_MIN, MARGIN_MAX), 1),
    }


def _rules(model: PageModel) -> dict[int, list[Graphic]]:
    return {
        p.number: [
            g for g in p.graphics
            if g.weight <= RULE_MAX_WEIGHT and (g.x1 - g.x0) >= RULE_MIN_PAGE_SHARE * p.width
        ]
        for p in model.pages
    }  # fmt: skip


def _caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) >= CASE_UPPER_SHARE * len(letters)


def _is_title_case(text: str) -> bool:
    words = [w for w in text.split() if w[:1].isalpha()]
    return bool(words) and all(w[0].isupper() for w in words if len(w) > 3)


# ---------------------------------------------------------------------------- the parts


def _heading_style(
    model: PageModel, lines: Sequence[_L], body: float, body_font: str, notes: list[str]
) -> tuple[dict[str, Any], dict[str, Any], FontChoice, float]:
    """(heading spec, spacing bits, heading font, heading size)."""
    headings = [ln for ln in lines if ln.role is Role.SECTION_HEADING]
    spans = _spans(headings)
    choice = map_font(_dominant_font(spans, body_font))  # no headings: they share the body's font
    raw_size = _step(_median([s.size for s in spans], body))
    size = _clamp(raw_size, HEADING_SIZE_MIN, HEADING_SIZE_MAX)
    if size != raw_size:
        notes.append(f"the headings are {raw_size:g} pt; drawn at {size:g} pt")
    titles = [ln.line.text.strip() for ln in headings]
    smallcaps = any(jx.is_smallcaps(s.font) for s in spans) or _mixed_size_capitals(headings)
    if smallcaps:
        case = "smallcaps"
    elif titles and sum(_caps(t) for t in titles) > len(titles) / 2:
        case = "upper"
    elif titles and sum(_is_title_case(t) for t in titles) > len(titles) / 2:
        case = "title"
    else:
        case = "as_is"
    bold = (
        bool(headings) and sum(all(s.bold for s in ln.spans) for ln in headings) > len(headings) / 2
    )
    if case == "smallcaps" and not choice.family.has_smallcaps("bold" if bold else "regular"):
        if bold and choice.family.has_smallcaps("regular"):
            bold = False
            notes.append(f"{choice.family.name} has no bold small caps; the headings are not bold")
        elif not choice.family.has_smallcaps("regular"):
            case = "upper"
            notes.append(f"{choice.family.name} has no small caps; the headings are in capitals")
    rules = _rules(model)
    places: list[str] = []
    weights: list[float] = []
    for ln in headings:
        for g in rules.get(ln.page, []):
            if RULE_BEFORE_PT <= g.top - ln.line.bottom <= RULE_REACH_PT:
                places.append("below")
                weights.append(g.weight)
                break
            if RULE_BEFORE_PT <= ln.line.top - g.bottom <= RULE_REACH_PT:
                places.append("above")
                weights.append(g.weight)
                break
    rule = "none"
    if places and len(places) > len(headings) / 2:
        rule = Counter(places).most_common(1)[0][0]
    spec = {
        "case": case, "bold": bold, "rule": rule,
        "rule_weight_pt": round(
            _clamp(_median(weights, DEFAULT_RULE_WEIGHT_PT), RULE_WEIGHT_MIN, RULE_WEIGHT_MAX), 2
        ),
        "space_before_pt": 0.0, "space_after_pt": 0.0,
    }  # fmt: skip
    return spec, {"headings": headings}, choice, size


def _mixed_size_capitals(headings: Sequence[_L]) -> bool:
    """Small caps made by shrinking capitals (no small-caps font): one line, capital letters in two
    sizes. Most headings must look like that."""

    def faked(ln: _L) -> bool:
        text = ln.line.text.strip()
        sizes = sorted({round(s.size, 1) for s in ln.spans})
        return _caps(text) and len(sizes) > 1 and sizes[0] < SMALLCAPS_SIZE_RATIO * sizes[-1]

    return bool(headings) and sum(faked(ln) for ln in headings) > len(headings) / 2


def _gap_above(ln: _L, previous: _L | None, natural: float) -> float | None:
    if previous is None or previous.page != ln.page:
        return None
    return ln.line.baseline - previous.line.baseline - natural


def _spacing(
    lines: Sequence[_L], body: float, bullets: Sequence[_L], heading_spec: dict[str, Any]
) -> tuple[dict[str, float], float]:
    """(spacing spec, item_sep_pt)."""
    natural = LEADING * body
    steps = [
        ln.line.baseline - prev.line.baseline
        for prev, ln in pairwise(lines)
        if prev.page == ln.page and ln.role is Role.BULLET_CONT
        and prev.role in (Role.BULLET, Role.BULLET_CONT)
    ]  # fmt: skip
    spread = _clamp(_median(steps, natural) / natural, LINE_SPREAD_MIN, LINE_SPREAD_MAX)
    leading = natural * spread
    section: list[float] = []
    entry: list[float] = []
    item: list[float] = []
    for prev, ln in pairwise(lines):
        gap = _gap_above(ln, prev, leading)
        if gap is None:
            continue
        if ln.role is Role.SECTION_HEADING:
            section.append(gap)
        elif ln.role is Role.ENTRY_ROW and prev.role in (Role.BULLET, Role.BULLET_CONT):
            entry.append(gap)
        elif ln.role is Role.BULLET and prev.role is Role.BULLET:
            item.append(gap)
    spacing = {
        "line_spread": round(spread, 3),
        "section_gap_pt": DEFAULT_SECTION_GAP_PT
        if not section
        else round(_clamp(_low(section, 0.0) - SECTION_GAP_OFFSET_PT, 0.0, GAP_MAX), 1),
        "entry_gap_pt": DEFAULT_ENTRY_GAP_PT
        if not entry
        else round(_clamp(_low(entry, 0.0) - ENTRY_GAP_OFFSET_PT, 0.0, ENTRY_GAP_MAX), 1),
    }
    return spacing, round(_clamp(_low(item, 0.0), 0.0, ITEM_SEP_MAX), 1)


def _after_heading(lines: Sequence[_L], leading: float) -> float:
    gaps = [
        nxt.line.baseline - ln.line.baseline - leading
        for ln, nxt in pairwise(lines)
        if ln.role is Role.SECTION_HEADING and nxt.page == ln.page
    ]
    return round(_clamp(_low(gaps, 0.0), 0.0, GAP_MAX), 1)


def _bullets(
    lines: Sequence[_L], left: float, body: float, item_sep: float, notes: list[str]
) -> tuple[dict[str, Any], list[_L]]:
    bullets = [ln for ln in lines if ln.role is Role.BULLET]
    glyphs = Counter(ln.glyph for ln in bullets if ln.glyph is not None)
    mapped = DEFAULT_GLYPH
    if glyphs:
        top = glyphs.most_common(1)[0][0]
        mapped = BULLET_GLYPHS.get(top, DEFAULT_GLYPH)
    elif bullets:
        mapped = "none"
    indents = [ln.line.x0 - left for ln in bullets if ln.glyph is not None]
    with_bold = sum(
        any(s.bold for s in ln.spans) and not all(s.bold for s in ln.spans) for ln in bullets
    )
    sizes = [s.size for ln in bullets for s in ln.spans]
    size = _step(_median(sizes, body))
    clamped = _clamp(size, BULLET_SIZE_MIN, BULLET_SIZE_MAX)
    if clamped != size:
        notes.append(f"the bullet text is {size:g} pt; drawn at {clamped:g} pt")
        size = clamped
    return {
        "glyph": mapped,
        "indent_pt": round(_clamp(_median(indents, DEFAULT_BULLET_INDENT_PT), 0.0, INDENT_MAX), 1),
        "item_sep_pt": item_sep,
        "size_pt": size if abs(size - body) >= NEXT_STEP_TOLERANCE else None,
        "bold_keywords": bool(bullets) and with_bold > BOLD_KEYWORD_SHARE * len(bullets),
    }, bullets


def _links(
    model: PageModel, lines: Sequence[_L], body_color: str, notes: list[str]
) -> tuple[dict[str, Any], str]:
    links: list[tuple[int, Link]] = [(p.number, k) for p in model.pages for k in p.links]
    colors: Counter[str] = Counter()
    underlined = shown = 0
    protocol = False
    for page, link in links:
        spans = [
            s for ln in lines if ln.page == page for s in ln.spans
            if s.x0 < link.x1 and link.x0 < s.x1
            and link.top - LINK_SLACK_PT <= (s.top + s.bottom) / 2 <= link.bottom + LINK_SLACK_PT
        ]  # fmt: skip
        if not spans:
            continue
        shown += 1
        colors[_dominant_color(spans)] += 1
        protocol = protocol or any(s.text.lstrip().lower().startswith("http") for s in spans)
        graphics = next(p.graphics for p in model.pages if p.number == page)
        if any(
            0 <= g.top - link.bottom <= UNDERLINE_REACH_PT + LINK_SLACK_PT
            and g.x0 <= link.x1 and g.x1 >= link.x0
            and (g.x1 - g.x0) <= 2 * (link.x1 - link.x0) + UNDERLINE_WIDTH_SLACK_PT
            for g in graphics
        ):  # fmt: skip
            underlined += 1
    color = colors.most_common(1)[0][0] if colors else body_color
    style = "plain"
    if shown and not _is_black(color) and color != body_color:
        style = "colored"
        if underlined > shown / 2:
            notes.append("the links are coloured and underlined; drawn coloured, not underlined")
    elif shown and underlined > shown / 2:
        style = "underline"
    return {"style": style, "show_protocol": protocol}, color


def _entry_rows(
    hints: Mapping[str, Any], base: float, notes: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """(the style's entry rows, per-section plain row overrides) from the content hints."""
    plans: Mapping[str, Any] = hints.get("entry_rows", {})
    styles: Mapping[str, Any] = hints.get("entry_styles", {})
    if not plans:
        return [
            {"left": {"fields": ["title"]}, "right": {"fields": ["dates"]}},
            {"left": {"fields": ["org"]}, "right": {"fields": ["location"]}},
        ], {}  # fmt: skip
    lead = next((t for t in SECTION_PRIORITY if t in plans), next(iter(plans)))

    def plain(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        return [
            {"left": {"fields": r["left"]["fields"]},
             **({"right": {"fields": r["right"]["fields"]}} if r.get("right") else {})}
            for r in rows
        ]  # fmt: skip

    def slot(
        spec: Mapping[str, Any] | None, look: Mapping[str, Any] | None
    ) -> dict[str, Any] | None:
        if spec is None:
            return None
        out: dict[str, Any] = {"fields": spec["fields"]}
        if look:
            out["bold"], out["italic"] = bool(look["bold"]), bool(look["italic"])
            if abs(look["size"] - base) >= NEXT_STEP_TOLERANCE:
                out["size_pt"] = _clamp(look["size"], SLOT_SIZE_MIN, SLOT_SIZE_MAX)
        return out

    rows = []
    for k, row in enumerate(plans[lead]):
        look = styles.get(lead, [])[k] if k < len(styles.get(lead, [])) else {}
        left = slot(row["left"], look.get("left"))
        right = slot(row.get("right"), look.get("right"))
        rows.append({"left": left, **({"right": right} if right else {})})
    lead_looks = [
        {side: (tuple(v.items()) if v else None) for side, v in row.items()}
        for row in styles.get(lead, [])
    ]
    for t in plans:
        others = [
            {side: (tuple(v.items()) if v else None) for side, v in row.items()}
            for row in styles.get(t, [])
        ]
        if t != lead and others != lead_looks:
            notes.append(f"the {t} entries are set differently from the {lead} ones; drawn alike")
    lead_plain = plain(plans[lead])
    overrides = {t: plain(r) for t, r in plans.items() if t != lead and plain(r) != lead_plain}
    return rows, overrides


# ---------------------------------------------------------------------------- the entry point


def _adapter_params(row_overrides: dict[str, Any], hints: Mapping[str, Any]) -> dict[str, Any]:
    """The generic adapter's params: per-section row fields, and how many contacts sat on each
    header line (a job title alone under the name stays alone; D-71)."""
    params: dict[str, Any] = {}
    if row_overrides:
        params["entry_rows"] = row_overrides
    lines = [n for n in hints.get("header_lines", []) if n > 0]
    if len(lines) > 1:
        params["header_lines"] = lines
    return params


def _minor_fonts(
    lines: Sequence[_L], roles: Sequence[FontChoice], notes: list[str]
) -> list[Substitution]:
    """Fonts the replica draws that no role names: another family for dates or titles. A family
    with at least `MINOR_FONT_SHARE` of the text is reported (a family the bundle can draw in one
    of the role families, as an italic face, is not a substitution)."""
    shares: Counter[str] = Counter()
    for ln in lines:
        for s in ln.spans:
            shares[family_name(s.font)] += len(s.text.strip())
    total = sum(shares.values()) or 1
    mapped = {c.ref.family for c in roles}
    body = roles[0]
    out: list[Substitution] = []
    for name, count in shares.most_common():
        if count / total < MINOR_FONT_SHARE or catalogue().ignored(name):
            continue
        choice = map_font(name)
        if choice.ref.family in mapped:  # drawn in a family a role already uses and reports
            continue
        pct = round(100 * count / total)
        short = name[:SUBSTITUTION_NAME_MAX]
        out.append(
            Substitution(
                original=short, family=body.family.id, match="closest",
                reason=f"used for {pct}% of the text; drawn in the body font",
            )
        )  # fmt: skip
        notes.append(f"{short} ({pct}% of the text) is drawn in {body.family.name}")
    return out


def extract_style(
    model: PageModel, content: ContentResult, overrides: Mapping[int, Role] | None = None
) -> StyleResult:
    """The generic adapter's `StyleSpec` for `model`, with the font substitutions and notes the
    user should see. `content` supplies the hints the text extraction gathered (bullet glyph,
    skills and header looks, which fields each entry row holds)."""
    info = inspect_lines(model, overrides)
    if not info:
        raise ReplicaUnsupported("too little text to read a style from")
    lines = _lines(model, info)
    notes: list[str] = []
    hints = content.report.hints

    body_lines = [ln for ln in lines if ln.role in BODY_ROLES]
    body_spans = _spans(body_lines) or _spans(lines)
    raw_body = _step(_median([s.size for s in body_spans for _ in s.text], DEFAULT_BASE_SIZE))
    body = _clamp(raw_body, BASE_SIZE_MIN, BASE_SIZE_MAX)
    if body != raw_body:
        notes.append(f"the body text is {raw_body:g} pt; drawn at {body:g} pt")
    body_choice = map_font(_dominant_font(body_spans))
    body_color = _dominant_color(body_spans)

    name_line = lines[0]
    name_choice = map_font(_dominant_font(name_line.spans))
    raw_name = _step(max(s.size for s in name_line.spans))
    name_size = _clamp(raw_name, NAME_SIZE_MIN, NAME_SIZE_MAX)
    if name_size != raw_name:
        notes.append(f"the name is {raw_name:g} pt; drawn at {name_size:g} pt")

    heading, extra, heading_choice, heading_size = _heading_style(
        model, lines, body, _dominant_font(body_spans), notes
    )
    margins = _margins(model, lines)
    spacing, item_sep = _spacing(lines, body, [], heading)
    spacing_leading = LEADING * body * spacing["line_spread"]
    heading["space_after_pt"] = _after_heading(lines, spacing_leading)
    bullets, bullet_lines = _bullets(lines, margins["left"], body, item_sep, notes)
    spacing, item_sep = _spacing(lines, body, bullet_lines, heading)
    bullets["item_sep_pt"] = item_sep
    links, link_color = _links(model, lines, body_color, notes)
    rows, row_overrides = _entry_rows(hints, body, notes)

    header = dict(hints.get("header", {}))
    header.setdefault("align", "center")
    if header.get("name_smallcaps"):
        series = "bold" if header.get("name_bold") else "regular"
        family = name_choice.family
        if not family.has_smallcaps(series):
            if series == "bold" and family.has_smallcaps("regular"):
                header["name_bold"] = False
                notes.append(f"{family.name} has no bold small caps; the name is not bold")
            else:
                header["name_smallcaps"] = False
                notes.append(f"{family.name} has no small caps; the name is in ordinary case")
    separator = header.get("contact_separator", " | ")
    if len(separator) > SEPARATOR_MAX:
        header["contact_separator"] = " | "
        notes.append("the contact separator is longer than the style allows; drawn as ' | '")

    if any(
        jx.is_smallcaps(s.font)
        for ln in lines
        if ln.role in BODY_ROLES or ln.role is Role.ENTRY_ROW
        for s in ln.spans
    ):
        notes.append("small caps in the entries or body text are drawn in ordinary case")
    subs_extra = _minor_fonts(lines, (body_choice, heading_choice, name_choice), notes)

    heading_color = _dominant_color(_spans(extra["headings"])) if extra["headings"] else body_color
    skills = {
        "label_bold": hints.get("label_bold", True),
        "label_suffix": hints.get("label_suffix", ":"),
        "separator": hints.get("separator", ", "),
    }
    data = {
        "adapter": "generic",
        "adapter_params": _adapter_params(row_overrides, hints),
        "page": {"size": _page_size(model, notes), "margins_pt": margins},
        "fonts": {
            "body": body_choice.ref.model_dump(mode="json"),
            "heading": heading_choice.ref.model_dump(mode="json"),
            "name": name_choice.ref.model_dump(mode="json"),
            "base_size_pt": body, "name_size_pt": name_size, "heading_size_pt": heading_size,
        },
        "colors": {"text": body_color, "heading": heading_color, "rule": heading_color,
                   "link": link_color},
        "header": header, "heading": heading, "entry_rows": rows, "bullets": bullets,
        "skills": skills, "links": links, "spacing": spacing,
    }  # fmt: skip
    style = StyleSpec.model_validate(data)
    subs: list[Substitution] = []
    for choice in (body_choice, heading_choice, name_choice):  # one entry per font family
        if choice.substitution is not None and choice.substitution not in subs:
            subs.append(choice.substitution)
    subs.extend(subs_extra)
    return StyleResult(style=style, substitutions=subs, notes=notes)


__all__ = ["StyleResult", "extract_style"]

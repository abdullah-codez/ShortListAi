"""Jake's adapter, reading side (M1-T7, REPLICA_ENGINE.md §2-4, D-58): `fingerprint` scores how
much a PDF looks like Jake's template, and `extract` rebuilds its content tree and style spec
from the template's known geometry.

The template's layout is fixed, so every line has one place:

- the first line is the name; lines up to the first heading are contacts, split at separator
  glyphs (`|` by default);
- a heading is a line that starts at the text's left edge (everything else in the body is
  indented by the list margin) in the heading font, usually with a full-width rule;
- in a section, a line whose first span is bold starts an entry (a second, italic row follows);
  a line led by a bullet glyph is a bullet, and lines that start where its text starts continue
  it; skills rows are a label and its items; summary and custom sections hold paragraphs.

Every line must land in a node. If one doesn't, `extract` raises `NotJakes` naming how many
lines were left over, and the caller falls back to the generic adapter (never silently drop
text, REPLICA_ENGINE.md §3).
"""

import itertools
import re
from dataclasses import dataclass, field
from typing import Any

from shortlist.docmodel.fonts import catalogue
from shortlist.docmodel.headings import section_type_for_heading
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import ContentTree, EntryRow, StyleSpec
from shortlist.docmodel.pagemodel import WORD_GAP_EM, Graphic, Line, PageModel, Span

from .params import JakesParams

PT_TO_BP = 72 / 72.27
# Jake's body text is \small: the class size for each \small size, in TeX pt (D-53).
SMALL_TO_CLASS_PT = {9.0: 10.0, 10.0: 10.95, 10.95: 12.0}
LEFT_TOLERANCE = 1.5  # pt: how far from the text's left edge a heading may start
RULE_GAP_PT = 8.0  # a heading's rule is within this distance of its baseline
FULL_WIDTH = 0.9  # a heading rule spans at least this share of the text width
# The name line's height above its baseline as a share of its size: the template's first line
# sits that far below the top margin (measured on the canonical sample; calibration refines it).
NAME_HEIGHT_EM = 0.694
SEPARATORS = {"|": " | ", "/": " / ", chr(0xB7): " · ", chr(0x2022): " • "}
BULLET_GLYPHS = {
    chr(0x2022): chr(0x2022), chr(0x2219): chr(0x2022), chr(0x2013): chr(0x2013),
    chr(0x25E6): chr(0x25E6), chr(0x25AA): chr(0x25AA), chr(0x25A0): chr(0x25AA),
}  # fmt: skip
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_PHONE = re.compile(r"^\+?[\d\s().\-]{7,}$")
_LOCATION = re.compile(r"^[A-Z][A-Za-z .'\-]+, [A-Z]{2}$")
_LINKISH = re.compile(r"^(?:https?://)?[\w\-]+(?:\.[\w\-]+)+(?:/\S*)?$")
_PAREN_SPLIT = re.compile(r",\s*(?![^()]*\))")


# Jake's own rows for sections JakesParams doesn't override: title | dates, then org | location.
DEFAULT_ROWS = [
    EntryRow.model_validate({"left": {"fields": ["title"]}, "right": {"fields": ["dates"]}}),
    EntryRow.model_validate({"left": {"fields": ["org"]}, "right": {"fields": ["location"]}}),
]


class NotJakes(ValueError):
    """The PDF doesn't follow Jake's template closely enough to extract it exactly."""


# ------------------------------------------------------------------ fingerprint

# Structure outweighs fonts: Jake's template set in another bundled font is still Jake's.
# Tuned on the corpus in M2 (REPLICA_ENGINE.md §2).
WEIGHTS = {
    "tex_producer": 0.15,
    "tex_fonts": 0.05,
    "centred_name": 0.15,
    "ruled_headings": 0.30,
    "entry_rows": 0.20,
    "small_bullets": 0.15,
}


def fingerprint(model: PageModel) -> float:
    """0..1: how much page 1 looks like Jake's template (REPLICA_ENGINE.md §2)."""
    if not model.pages or not model.pages[0].lines:
        return 0.0
    return round(sum(WEIGHTS[k] for k, hit in _features(model).items() if hit), 3)


def _features(model: PageModel) -> dict[str, bool]:
    page = model.pages[0]
    lines = page.lines
    producer = (model.meta.producer or "") + " " + (model.meta.creator or "")
    fonts = [s.font for line in lines for s in line.spans]
    tex_fonts = sum(1 for f in fonts if f.startswith(("LMRoman", "CM", "LMSans"))) / max(
        len(fonts), 1
    )
    name = lines[0]
    centre = (name.x0 + name.x1) / 2
    rules = _rules(page.graphics, page.width)
    headings = [line for line in lines[1:] if _has_rule(line, rules)]
    entry_rows = [
        line for line in lines
        if len(line.spans) >= 2 and line.spans[0].bold and line.spans[-1].x1 > line.x0 + 300
    ]  # fmt: skip
    bullets = [line for line in lines if line.spans and line.spans[0].text in BULLET_GLYPHS]
    return {
        "tex_producer": any(t in producer for t in ("pdfTeX", "XeTeX", "LuaTeX", "xdvipdfmx")),
        "tex_fonts": tex_fonts > 0.5,
        "centred_name": abs(centre - page.width / 2) < 6 and name.spans[0].size > 14,
        "ruled_headings": len(headings) >= 2,
        "entry_rows": len(entry_rows) >= 1,
        "small_bullets": len(bullets) >= 2
        and all(line.spans[0].size < line.spans[-1].size for line in bullets),
    }


# ------------------------------------------------------------------ extract


@dataclass
class _Ctx:
    lines: list[tuple[int, Line]]  # (page, line) in reading order
    rules: list[tuple[int, Graphic]]
    links: list[tuple[int, Any]]
    left: float
    right: float
    used: set[int] = field(default_factory=set)


def _rules(graphics: list[Graphic], page_width: float) -> list[Graphic]:
    return [
        g for g in graphics if g.kind == "line" and g.x1 - g.x0 >= FULL_WIDTH * 0.5 * page_width
    ]


def _has_rule(line: Line, rules: list[Graphic]) -> bool:
    return any(abs(g.top - line.baseline) <= RULE_GAP_PT + line.spans[0].size for g in rules)


def extract(model: PageModel) -> tuple[ContentTree, StyleSpec]:
    """Rebuild the tree and style of a Jake's-template PDF. Raises `NotJakes`."""
    lines = [(p.number, line) for p in model.pages for line in p.lines]
    if len(lines) < 3:
        raise NotJakes("too little text")
    page0 = model.pages[0]
    rules = [(p.number, g) for p in model.pages for g in _rules(p.graphics, p.width)]
    if rules:
        left, right = min(g.x0 for _, g in rules), max(g.x1 for _, g in rules)
    else:
        left, right = min(line.x0 for _, line in lines), max(line.x1 for _, line in lines)
    ctx = _Ctx(lines, rules, [(p.number, link) for p in model.pages for link in p.links],
               left, right)  # fmt: skip
    body = _body_style(lines)
    headings = _headings(ctx, body)
    if not headings:
        raise NotJakes("no section headings")
    header, header_style = _header(ctx, headings[0], page0.width)
    sections = []
    style_bits: dict[str, Any] = {}
    for n, start in enumerate(headings, start=1):
        end = headings[n] if n < len(headings) else len(lines)
        sections.append(_section(ctx, n, start, end, style_bits))
    if leftover := [i for i in range(len(lines)) if i not in ctx.used]:
        raise NotJakes(f"{len(leftover)} line(s) didn't fit the template")
    tree = ContentTree.model_validate(
        {"root": {"id": "doc", "kind": "document", "children": [header, *sections]}}
    )
    style = _style(model, ctx, headings, body, header_style, style_bits)
    return tree, style


def _body_style(lines: list[tuple[int, Line]]) -> tuple[str, float]:
    """The most common (font, size) by characters: the body text."""
    weight: dict[tuple[str, float], int] = {}
    for _, line in lines:
        for s in line.spans:
            key = (s.font, s.size)
            weight[key] = weight.get(key, 0) + len(s.text)
    return max(weight, key=lambda k: weight[k])


def _headings(ctx: _Ctx, body: tuple[str, float]) -> list[int]:
    out = []
    for i, (page, line) in enumerate(ctx.lines):
        if i == 0 or abs(line.x0 - ctx.left) > LEFT_TOLERANCE:
            continue
        first = line.spans[0]
        page_rules = [g for p, g in ctx.rules if p == page]
        heading_like = _has_rule(line, page_rules) or (first.font, first.size) != body
        if heading_like and all((s.font, s.size) == (first.font, first.size) for s in line.spans):
            out.append(i)
    # contacts can sit at the left edge too (left-aligned header): the first heading is the first
    # left-edge line after the contacts that has a rule or the heading font
    return out


def _join(spans: list[Span]) -> str:
    out = spans[0].text if spans else ""
    for a, b in itertools.pairwise(spans):
        out += (" " if b.x0 - a.x1 > WORD_GAP_EM * b.size else "") + b.text
    return out


def _link_for(ctx: _Ctx, page: int, span: Span) -> str | None:
    for p, link in ctx.links:
        inside_x = link.x0 - 1 <= (span.x0 + span.x1) / 2 <= link.x1 + 1
        inside_y = link.top - 2 <= (span.top + span.bottom) / 2 <= link.bottom + 2
        if p == page and inside_x and inside_y:
            return str(link.uri)
    return None


def _contact_type(text: str, url: str | None) -> str:
    if _EMAIL.match(text):
        return "email"
    if _PHONE.match(text) and sum(c.isdigit() for c in text) >= 7:
        return "phone"
    if url or _LINKISH.match(text):
        return "link"
    if _LOCATION.match(text):
        return "location"
    return "text"


def _header(
    ctx: _Ctx, first_heading: int, page_width: float
) -> tuple[dict[str, Any], dict[str, Any]]:
    _, name = ctx.lines[0]
    ctx.used.add(0)
    contacts: list[dict[str, Any]] = []
    separator = " | "
    for i in range(1, first_heading):
        cpage, line = ctx.lines[i]
        ctx.used.add(i)
        groups: list[list[Span]] = [[]]
        for s in line.spans:
            if s.text.strip() in SEPARATORS:
                separator = SEPARATORS[s.text.strip()]
                groups.append([])
            else:
                groups[-1].append(s)
        for group in groups:
            if not group:
                continue
            text = _join(group)
            pieces, inline_sep = _split_contacts(text) if len(groups) == 1 else ([text], None)
            if inline_sep:
                separator = inline_sep
            for piece, (x0, x1) in zip(pieces, _piece_ranges(group, text, pieces), strict=True):
                url = _link_in(ctx, cpage, x0, x1, group[0])
                fields: dict[str, Any] = {"type": _contact_type(piece, url), "text": piece}
                if url:
                    fields["url"] = url
                contacts.append(
                    {"id": f"c{len(contacts) + 1}", "kind": "contact", "fields": fields}
                )
    first = name.spans[0]
    style = {
        "align": "center" if abs((name.x0 + name.x1) / 2 - page_width / 2) < 6 else "left",
        "name_bold": first.bold,
        "name_smallcaps": "Caps" in first.font,
        "contact_separator": separator,
        "contact_lines": 2 if first_heading - 1 >= 2 else 1,
    }
    node = {"id": "header", "kind": "header", "fields": {"name": _join(name.spans)},
            "children": contacts}  # fmt: skip
    return node, style


def _split_contacts(text: str) -> tuple[list[str], str | None]:
    """Contacts written with a text separator in one span, and that separator."""
    for sep in (" | ", " / ", " \u00b7 ", " \u2022 "):
        if sep in text:
            return [t.strip() for t in text.split(sep) if t.strip()], sep
    if ", " in text and "@" in text:  # comma-separated contacts (a location keeps its comma)
        return [t.strip() for t in text.split(", ") if t.strip()], ", "
    return [text], None


def _piece_ranges(group: list[Span], text: str, pieces: list[str]) -> list[tuple[float, float]]:
    """Each piece's x-range, estimated from its share of the text (one span holds them all)."""
    if len(pieces) == 1:
        return [(group[0].x0, group[-1].x1)]
    x0, x1 = group[0].x0, group[-1].x1
    per_char = (x1 - x0) / max(len(text), 1)
    out, at = [], 0
    for piece in pieces:
        start = text.index(piece, at)
        out.append((x0 + start * per_char, x0 + (start + len(piece)) * per_char))
        at = start + len(piece)
    return out


def _link_in(ctx: _Ctx, page: int, x0: float, x1: float, span: Span) -> str | None:
    middle_y = (span.top + span.bottom) / 2
    for p, link in ctx.links:
        overlap = min(x1, link.x1) - max(x0, link.x0)
        if p == page and overlap > 0.5 * (x1 - x0) and link.top - 2 <= middle_y <= link.bottom + 2:
            return str(link.uri)
    return None


def _section_type(title: str) -> SectionType:
    found = section_type_for_heading(title)
    return found if found is not None else "custom"


def _section(ctx: _Ctx, n: int, start: int, end: int, bits: dict[str, Any]) -> dict[str, Any]:
    _, heading = ctx.lines[start]
    ctx.used.add(start)
    title = _join(heading.spans)
    if title.isupper():  # the style upper-cases it anyway; keep the words as written usually are
        title = _title_case(title)
    section_type = _section_type(title)
    node: dict[str, Any] = {
        "id": f"s{n}", "kind": "section", "fields": {"type": section_type, "title": title},
        "children": [],
    }  # fmt: skip
    body = list(range(start + 1, end))
    if section_type == "skills":
        node["children"] = _skills(ctx, n, body, bits)
    elif section_type in ("summary", "custom") and not any(_is_entry_row(ctx, i) for i in body):
        node["children"] = _paragraphs(ctx, n, body)
    else:
        node["children"] = _entries(ctx, n, section_type, body, bits)
    return node


_SMALL_WORDS = frozenset(
    {"of", "and", "the", "in", "for", "to", "on", "at", "a", "an", "or", "with"}
)


def _title_case(text: str) -> str:
    """ "TECHNICAL SKILLS" -> "Technical Skills" (small words stay lower case after the first)."""
    words = text.lower().split(" ")
    return " ".join(
        w if (k and w in _SMALL_WORDS) else w[:1].upper() + w[1:] for k, w in enumerate(words)
    )


def _is_entry_row(ctx: _Ctx, i: int) -> bool:
    line = ctx.lines[i][1]
    return bool(line.spans) and line.spans[0].bold and line.spans[0].text not in BULLET_GLYPHS


def _skills(ctx: _Ctx, n: int, body: list[int], bits: dict[str, Any]) -> list[dict[str, Any]]:
    """Skills rows: a label (bold, or before ": ") and its items. A row that wraps continues on
    lines that start with neither, so each row's text is gathered first and split once."""
    rows: list[dict[str, Any]] = []
    for i in body:
        line = ctx.lines[i][1]
        ctx.used.add(i)
        spans = line.spans
        if spans[0].bold and len(spans) > 1:
            rows.append({"label": spans[0].text, "rest": _join(spans[1:])})
            bits.setdefault("label_bold", True)
        elif (labelled := _plain_label(line)) is not None:
            label, suffix, rest = labelled
            rows.append({"label": label, "rest": suffix + " " + rest})
            bits.setdefault("label_bold", False)
        elif rows:
            rows[-1]["rest"] += " " + line.text  # a wrapped row continues
        else:
            rows.append({"label": "", "rest": line.text})
    out: list[dict[str, Any]] = []
    for k, row in enumerate(rows, start=1):
        rest = row["rest"]
        stripped = rest.lstrip()
        suffix = ":" if stripped.startswith(":") else (" -" if stripped.startswith("-") else "")
        if suffix == "" and rest.startswith(" -"):
            suffix = " -"
        bits.setdefault("label_suffix", suffix)
        items_text = stripped[len(suffix.strip()) :].strip() if suffix else stripped
        sep = next((x for x in (" | ", " \u00b7 ") if x in items_text), ", ")
        bits.setdefault("separator", sep)
        items = items_text.split(sep.strip()) if sep != ", " else _PAREN_SPLIT.split(items_text)
        node: dict[str, Any] = {"id": f"s{n}.r{k}", "kind": "skills_row",
                                "items": [t.strip() for t in items if t.strip()]}  # fmt: skip
        if row["label"].strip():
            node["fields"] = {"label": row["label"].strip()}
        out.append(node)
    return out


def _plain_label(line: Line) -> tuple[str, str, str] | None:
    """(label, suffix, items) for a skills row whose label isn't bold: a short label before ": "
    or " - " at the start of the line. None for a wrapped continuation."""
    text = line.text
    for suffix in (": ", " - "):
        label, found, rest = text.partition(suffix)
        if found and 0 < len(label) <= 40 and not any(ch in label for ch in ",|"):
            return label, suffix.rstrip(), rest
    return None


def _paragraphs(ctx: _Ctx, n: int, body: list[int]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    prev: Line | None = None
    for i in body:
        line = ctx.lines[i][1]
        ctx.used.add(i)
        step = line.baseline - prev.baseline if prev else 0.0
        wrapped = prev is not None and 0 < step <= 1.25 * line.spans[0].size * 1.2
        if wrapped and out and line.x0 >= prev.x0 - 1:  # type: ignore[union-attr]
            out[-1]["runs"] += _runs(ctx, ctx.lines[i][0], line.spans, lead_space=True)
        else:
            out.append({"id": f"s{n}.p{len(out) + 1}", "kind": "paragraph",
                        "runs": _runs(ctx, ctx.lines[i][0], line.spans)})  # fmt: skip
        prev = line
    for p in out:
        p["runs"] = _merge(p["runs"])
    return out


def _runs(
    ctx: _Ctx, page: int, spans: list[Span], *, lead_space: bool = False
) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    prev: Span | None = None
    for s in spans:
        gap = prev is not None and s.x0 - prev.x1 > WORD_GAP_EM * s.size
        text = (" " if gap or (lead_space and not runs) else "") + s.text
        run: dict[str, Any] = {"text": text}
        if s.bold:
            run["bold"] = True
        if s.italic:
            run["italic"] = True
        if url := _link_for(ctx, page, s):
            run["url"] = url
        runs.append(run)
        prev = s
    return runs


def _merge(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in runs:
        style = {k: v for k, v in r.items() if k != "text"}
        if out and {k: v for k, v in out[-1].items() if k != "text"} == style:
            out[-1]["text"] += r["text"]
        else:
            out.append(dict(r))
    return out


def _rows_for(section_type: SectionType) -> tuple[list[EntryRow], str]:
    params = JakesParams()
    rows = params.entry_rows.get(section_type) or DEFAULT_ROWS
    return list(rows), params.layouts.get(section_type, "subheading")


def _split_row(line: Line, right_edge: float) -> tuple[list[Span], list[Span]]:
    """A row's left and right-aligned spans: the right side ends at the text's right edge after
    a wide gap."""
    spans = line.spans
    for k in range(len(spans) - 1, 0, -1):
        if spans[-1].x1 >= right_edge - 12 and spans[k].x0 - spans[k - 1].x1 > 3 * spans[k].size:
            return spans[:k], spans[k:]
    return spans, []


def _entries(
    ctx: _Ctx, n: int, section_type: SectionType, body: list[int], bits: dict[str, Any]
) -> list[dict[str, Any]]:
    rows_spec, layout = _rows_for(section_type)
    entries: list[dict[str, Any]] = []
    bullet_x: float | None = None
    for i in body:
        page, line = ctx.lines[i]
        first = line.spans[0]
        if first.text in BULLET_GLYPHS and entries:
            bits.setdefault("glyph", BULLET_GLYPHS[first.text])
            bits.setdefault("bullet_size", first.size)
            entry = entries[-1]
            entry.setdefault("children", []).append({
                "id": f"{entry['id']}.b{len(entry.get('children', [])) + 1}", "kind": "bullet",
                "runs": _runs(ctx, page, line.spans[1:]),
            })  # fmt: skip
            bullet_x = line.spans[1].x0 if len(line.spans) > 1 else None
            ctx.used.add(i)
            continue
        if bullet_x is not None and abs(line.x0 - bullet_x) <= 1.5 and entries:
            bullets = entries[-1]["children"]
            bullets[-1]["runs"] += _runs(ctx, page, line.spans, lead_space=True)
            bits["wrap_step"] = line.baseline - ctx.lines[i - 1][1].baseline
            ctx.used.add(i)
            continue
        bullet_x = None
        if _is_entry_row(ctx, i) or not entries or entries[-1]["_rows"] >= len(rows_spec):
            entries.append({"id": f"s{n}.e{len(entries) + 1}", "kind": "entry", "fields": {},
                            "_rows": 0})  # fmt: skip
        entry = entries[-1]
        spec = rows_spec[min(entry["_rows"], len(rows_spec) - 1)]
        left, right = _split_row(line, ctx.right)
        _fill(entry, spec.left.fields, left, layout == "project")
        if spec.right and right:
            _fill(entry, spec.right.fields, right, False)
        entry["_rows"] += 1
        ctx.used.add(i)
    for entry in entries:
        entry.pop("_rows")
        for b in entry.get("children", []):
            b["runs"] = _merge(b["runs"])
    return entries


def _fill(entry: dict[str, Any], names: list[str], spans: list[Span], project: bool) -> None:
    if not spans:
        return
    if project and "items" in names:
        sep = next((k for k, s in enumerate(spans) if s.text.strip() in SEPARATORS), None)
        title = spans[:sep] if sep is not None else spans
        entry["fields"]["title"] = _join(title)
        if sep is not None:
            entry["items"] = [t.strip() for t in _PAREN_SPLIT.split(_join(spans[sep + 1 :]))]
        return
    text = _join(spans)
    entry["fields"][names[0]] = text


# ------------------------------------------------------------------ style


def _hex(color: tuple[float, ...] | None) -> str:
    if not color:
        return "#000000"
    if len(color) == 1:
        color = (color[0],) * 3
    if len(color) == 4:  # CMYK
        c, m, y, k = color
        color = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return "#" + "".join(f"{round(max(0.0, min(1.0, v)) * 255):02x}" for v in color[:3])


def _font_ref(name: str) -> dict[str, Any]:
    found = catalogue().match(name)
    if found is None:
        return {"family": "latin-modern-roman", "match": "closest", "original_name": name}
    family, kind = found
    return {"family": family.id, "match": kind, "original_name": name}


def _margin(value: float) -> float:
    return round(max(18.0, min(72.0, value)), 1)  # StyleSpec bounds


def _class_size(body_bp: float) -> float:
    body_pt = body_bp / PT_TO_BP
    small = min(SMALL_TO_CLASS_PT, key=lambda s: abs(s - body_pt))
    return round(SMALL_TO_CLASS_PT[small] * PT_TO_BP, 3)


def _style(
    model: PageModel, ctx: _Ctx, headings: list[int], body: tuple[str, float],
    header: dict[str, Any], bits: dict[str, Any],
) -> StyleSpec:  # fmt: skip
    page = model.pages[0]
    size = "a4" if abs(page.width - 595.28) < 2 and abs(page.height - 841.89) < 2 else "letter"
    _, name = ctx.lines[0]
    top = name.baseline - NAME_HEIGHT_EM * name.spans[0].size
    left, right = ctx.left, page.width - ctx.right
    _, heading = ctx.lines[headings[0]]
    hspan = heading.spans[0]
    hpage = ctx.lines[headings[0]][0]
    below = [g for p, g in ctx.rules if p == hpage and 0 < g.top - heading.baseline <= RULE_GAP_PT]
    above = [
        g for p, g in ctx.rules if p == hpage and 0 < heading.baseline - g.top <= 3 * hspan.size
    ]
    rule = "below" if below else ("above" if above else "none")
    weight = (below or above)[0].weight if (below or above) else 0.4
    case = "smallcaps" if "Caps" in hspan.font else ("upper" if heading.text.isupper() else "as_is")
    body_font, body_size = body
    body_color = next(
        (s.color for _, line in ctx.lines for s in line.spans if s.font == body_font), None
    )
    link_spans = [s for p, line in ctx.lines for s in line.spans if _link_for(ctx, p, s)]
    link_color = _hex(link_spans[0].color) if link_spans else "#000000"
    underline = any(g.kind == "line" and g.x1 - g.x0 < 0.5 * page.width for g in page.graphics)
    links = "colored" if link_color != _hex(body_color) else ("underline" if underline else "plain")
    # line_spread can't be read off a wrap reliably (a tall font adds \lineskip), so it stays
    # at the template's default; calibration (M2) tunes it against the original.
    spread = 1.0
    margin = round(max(18.0, min(72.0, top)), 1)
    data: dict[str, Any] = {
        "adapter": "jakes",
        "page": {"size": size, "margins_pt": {
            "top": margin, "bottom": margin,
            "left": _margin(left), "right": _margin(right),
        }},
        "fonts": {
            "body": _font_ref(body_font), "heading": _font_ref(hspan.font),
            "name": _font_ref(name.spans[0].font), "base_size_pt": _class_size(body_size),
            "name_size_pt": round(name.spans[0].size, 3), "heading_size_pt": round(hspan.size, 3),
        },
        "colors": {"text": _hex(body_color), "heading": _hex(hspan.color),
                   "rule": _hex(hspan.color), "link": link_color},
        "header": header,
        "heading": {"case": case, "bold": hspan.bold, "rule": rule,
                    "rule_weight_pt": round(min(3.0, weight), 2)},
        "entry_rows": [r.model_dump(mode="json") for r in DEFAULT_ROWS],
        "bullets": {"glyph": bits.get("glyph", "none")},
        "skills": {"label_bold": bits.get("label_bold", True),
                   "label_suffix": bits.get("label_suffix", ":"),
                   "separator": bits.get("separator", ", ")},
        "links": {"style": links},
        "spacing": {"line_spread": spread},
    }  # fmt: skip
    return StyleSpec.model_validate(data)

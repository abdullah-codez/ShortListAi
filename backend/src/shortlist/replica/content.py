"""Generic content extraction (M2-T3; docs/REPLICA_ENGINE.md §3, Tier B).

`extract_content(model)` turns a PDF's `PageModel` into a content tree with no template knowledge:

1. **Features** per line: size, bold/italic/caps, a leading bullet glyph, a right-aligned part,
   the gap above, a rule below.
2. **Roles** by rules, each with a confidence: `name`, `contact`, `section_heading`,
   `entry_row`, `bullet`, `bullet_cont`, `paragraph`, `skills_row`, `other`. Lines below
   `CONFIDENT` are reported as ambiguous, and `overrides` lets the caller (M2-T4's model batch)
   settle them. The extractor never calls a model itself.
3. **Assembly**: headings open sections (the type comes from the synonym table), consecutive
   `entry_row` lines form an entry, bullets merge with their wrapped lines (keeping bold, italic
   and link runs), skills rows split into label and items. Which field a row's left and right side
   hold is decided per section from all its entries together, so every entry of a section keeps one
   geometry (the style's `entry_rows`).
4. **Coverage gate**: every non-space character on the page must end up in a node, or be a bullet
   glyph or separator the style reproduces. Anything else is `needs_review`, with the unplaced
   lines listed (by index, never by text).

Nothing here writes LaTeX, and nothing is invented: a field is filled from page text only.
"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from shortlist.adapters.jakes import extract as jx
from shortlist.docmodel.headings import section_type_for_heading
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import ITEM_MAX, ContentTree
from shortlist.docmodel.pagemodel import Graphic, Line, PageModel, Span


class Role(StrEnum):
    NAME = "name"
    CONTACT = "contact"
    SECTION_HEADING = "section_heading"
    ENTRY_ROW = "entry_row"
    BULLET = "bullet"
    BULLET_CONT = "bullet_cont"
    PARAGRAPH = "paragraph"
    SKILLS_ROW = "skills_row"
    OTHER = "other"


CONFIDENT = 0.7  # REPLICA_ENGINE.md §3: below this a line goes to the model batch
HEADING_WORDS = 6  # a heading is at most this many words
HEADING_RULE_GAP = 9.0  # pt: a heading's rule starts within this distance below its text
RULE_SHARE = 0.6  # a rule spans at least this share of the text width
LARGE_HEADING = 1.0  # pt over the body size: a heading set larger than the body
WRAP_SLACK = 0.15  # a line ending within this share of the text width of its edge may wrap
PARAGRAPH_STEP = 1.5  # x the size: a larger baseline step starts a new paragraph
INDENT_TOLERANCE = 2.0  # pt
MAX_ENTRY_ROWS = 3
SUBROW_WORDS = 14  # a line this short under an entry row may be the entry's next row
LABEL_MAX = 60  # characters in a skills label
DATE_MAX = 40
LOCATION_MAX = 40

_BULLET_CODES = (
    0x2022, 0x25E6, 0x25AA, 0x25AB, 0x25A0, 0x25A1, 0x25CF, 0x25CB, 0x2023, 0x2043, 0x2219,
    0x00B7, 0x25BA, 0x25B8, 0x25B6, 0x27A2, 0x27A4, 0x2794, 0x2713, 0x2714, 0x2605, 0x2606,
    0x25D8, 0x25D9,
)  # fmt: skip
_BULLETS = frozenset(chr(c) for c in _BULLET_CODES)
EN_DASH, EM_DASH = chr(0x2013), chr(0x2014)
_DASH_BULLETS = frozenset("-*" + EN_DASH + EM_DASH)  # a bullet only when followed by a space
# Characters a replica may leave out without losing text: bullet glyphs, contact separators.
EXEMPT = _BULLETS | _DASH_BULLETS | frozenset("|/" + chr(0x00B7) + chr(0x2022) + EM_DASH)
_DATE = re.compile(
    r"(?:19|20)\d\d|\b(?:present|current|ongoing|now|to date|till date)\b|"
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*'?\d{2,4}\b",
    re.IGNORECASE,
)
_LOCATION = re.compile(r"^[A-Z][A-Za-z.' \-]+(?:,\s*[A-Za-z.' \-]{2,30}){1,2}$|^Remote$")
_LABEL = re.compile(
    rf"^(?P<label>[^:|]{{1,{LABEL_MAX}}}?)\s*(?P<suffix>:|\s[-{EN_DASH}])\s*(?P<rest>.*)$"
)
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"\+?\d[\d\s().\-]{7,}")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w\-]+\.(?:com|org|net|io|dev|edu|co)\b", re.I)

_TITLE_WORDS = frozenset(
    [
        "engineer",
        "developer",
        "intern",
        "internship",
        "manager",
        "analyst",
        "scientist",
        "lead",
        "director",
        "assistant",
        "consultant",
        "designer",
        "researcher",
        "associate",
        "architect",
        "specialist",
        "officer",
        "president",
        "head",
        "coordinator",
        "administrator",
        "trainee",
        "fellow",
        "instructor",
        "teacher",
        "tutor",
        "programmer",
        "technician",
        "executive",
        "founder",
        "cofounder",
        "co-founder",
        "volunteer",
        "member",
        "representative",
        "advisor",
        "ambassador",
        "captain",
        "chair",
        "secretary",
        "treasurer",
        "mentor",
        "student",
    ]
)
_DEGREE_WORDS = frozenset(
    [
        "bachelor",
        "bachelors",
        "master",
        "masters",
        "phd",
        "ph.d",
        "doctor",
        "doctorate",
        "diploma",
        "mba",
        "bsc",
        "b.sc",
        "bs",
        "b.s",
        "msc",
        "m.sc",
        "ms",
        "m.s",
        "btech",
        "b.tech",
        "mtech",
        "m.tech",
        "be",
        "b.e",
        "me",
        "m.e",
        "bba",
        "bca",
        "mca",
        "degree",
        "honours",
        "honors",
        "certificate",
        "matriculation",
        "intermediate",
    ]
)
_ORG_WORDS = frozenset(
    [
        "inc",
        "inc.",
        "llc",
        "ltd",
        "ltd.",
        "limited",
        "corp",
        "corp.",
        "corporation",
        "company",
        "university",
        "college",
        "school",
        "institute",
        "labs",
        "lab",
        "technologies",
        "technology",
        "systems",
        "solutions",
        "pvt",
        "pvt.",
        "group",
        "bank",
        "hospital",
        "foundation",
        "society",
        "academy",
        "gmbh",
        "co",
        "co.",
        "studio",
        "studios",
        "software",
        "services",
        "consulting",
        "university.",
        "institution",
        "agency",
        "association",
        "club",
        "department",
    ]
)
_ENTRY_SECTIONS = frozenset(
    {
        "experience",
        "education",
        "projects",
        "leadership",
        "awards",
        "certifications",
        "publications",
    }
)


class ContentReport(BaseModel):
    """What the extractor found, for the review screen and the eval. No document text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ok: bool  # the coverage gate passed and the tree is valid
    lines: int
    roles: dict[str, int]  # role -> line count
    ambiguous: list[int]  # line indices with confidence below CONFIDENT
    unplaced: list[int]  # line indices no node holds
    missing_chars: int  # non-space characters on the page that no node holds
    extra_chars: int  # characters in the tree that are not on the page
    icon_glyphs: int  # decorative icon-font glyphs the replica does not reproduce (D-62)
    problems: list[str]  # why `ok` is false
    hints: dict[str, Any]  # style hints for M2-T5: header, bullet glyph, skills, entry rows


class ContentResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tree: ContentTree | None  # None only when no valid tree could be built
    report: ContentReport


# ------------------------------------------------------------------ line features


@dataclass
class _Line:
    i: int
    page: int
    line: Line
    glyph: str | None
    spans: list[Span]  # the line's spans after a bullet glyph
    left: list[Span]
    right: list[Span]
    size: float
    bold_led: bool
    bold_all: bool
    italic_all: bool
    caps: bool
    gap_above: float
    rule_below: bool = False
    role: Role = Role.OTHER
    conf: float = 0.5

    @property
    def text(self) -> str:
        return jx.join_spans(self.spans) if self.spans else ""

    @property
    def x0(self) -> float:
        return self.spans[0].x0 if self.spans else self.line.x0


def _lead(line: Line) -> tuple[str | None, list[Span]]:
    """(bullet glyph, the line's spans after it)."""
    first = line.spans[0]
    text = first.text.strip()
    if not text:
        return None, line.spans[1:] if len(line.spans) > 1 else line.spans
    ch = text[0]
    glyph = ch in _BULLETS or 0xE000 <= ord(ch) <= 0xF8FF
    dash = ch in _DASH_BULLETS and (len(text) == 1 or text[1] == " ")
    if not (glyph or dash):
        return None, line.spans
    if len(text) == 1:
        return ch, line.spans[1:]
    rest = text[1:].lstrip()
    if not rest:
        return ch, line.spans[1:]
    if not glyph and text[1] != " ":
        return None, line.spans
    cut = (first.x1 - first.x0) * (len(first.text) - len(rest)) / max(len(first.text), 1)
    return ch, [first.model_copy(update={"text": rest, "x0": first.x0 + cut}), *line.spans[1:]]


def _is_caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


def _features(model: PageModel, right_edge: float) -> list[_Line]:
    out: list[_Line] = []
    for page in model.pages:
        previous: Line | None = None
        for line in page.lines:
            if not line.text.strip():
                continue
            glyph, spans = _lead(line)
            if not spans:
                spans = line.spans
                glyph = None
            body = line.model_copy(update={"spans": spans})
            left, right = jx.split_row(body, right_edge)
            gap = line.top - previous.bottom if previous is not None else 999.0
            sizes: Counter[float] = Counter()
            for s in spans:
                sizes[round(s.size * 2) / 2] += len(s.text)
            out.append(
                _Line(
                    i=len(out), page=page.number, line=line, glyph=glyph, spans=spans, left=left,
                    right=right, size=max(sizes, key=lambda k: sizes[k]),
                    bold_led=spans[0].bold, bold_all=all(s.bold for s in spans),
                    italic_all=all(s.italic for s in spans),
                    caps=_is_caps(jx.join_spans(spans)), gap_above=gap,
                )
            )  # fmt: skip
            previous = line
    return out


def _body_size(lines: list[_Line]) -> float:
    weight: Counter[float] = Counter()
    for ln in lines:
        weight[ln.size] += sum(len(s.text) for s in ln.spans)
    return max(weight, key=lambda k: weight[k]) if weight else 10.0


def _rules(model: PageModel) -> dict[int, list[Graphic]]:
    out: dict[int, list[Graphic]] = {}
    for page in model.pages:
        out[page.number] = [
            g
            for g in page.graphics
            if g.weight <= 3.0 and (g.x1 - g.x0) >= RULE_SHARE * page.width * 0.6
        ]
    return out


# ------------------------------------------------------------------ roles


def _words(text: str) -> int:
    return len(text.split())


def _heading_text(ln: _Line) -> bool:
    text = ln.text.strip()
    return (
        bool(text)
        and ln.glyph is None
        and not ln.right
        and _words(text) <= HEADING_WORDS
        and not text.endswith((".", ",", ";"))
        and not _EMAIL.search(text)
    )


def _label_headings(lines: list[_Line], body: float, rules: dict[int, list[Graphic]]) -> None:
    """Section headings: the synonym table, a full-width rule, or the style the confident
    headings share. Sets `role` and `conf` on them."""
    for ln in lines[1:]:
        if not _heading_text(ln):
            continue
        text = ln.text.strip()
        synonym = section_type_for_heading(text) is not None
        styled = ln.bold_all or ln.caps or ln.size >= body + LARGE_HEADING
        ln.rule_below = any(
            0 <= g.top - ln.line.bottom <= HEADING_RULE_GAP or abs(g.top - ln.line.baseline) <= 3
            for g in rules.get(ln.page, [])
            if g.top >= ln.line.top - 1
        )
        if synonym and (styled or ln.rule_below):
            ln.role, ln.conf = Role.SECTION_HEADING, 0.95
        elif synonym or (ln.rule_below and styled):
            ln.role, ln.conf = Role.SECTION_HEADING, 0.85
        elif ln.rule_below:
            ln.role, ln.conf = Role.SECTION_HEADING, 0.75
        elif styled and ln.gap_above > 0.35 * ln.size:
            ln.conf = 0.55  # looks like a heading but nothing else says so: ambiguous
    signature = {
        (ln.size, ln.bold_all, ln.caps)
        for ln in lines
        if ln.role is Role.SECTION_HEADING and ln.conf >= 0.85
    }
    for ln in lines[1:]:
        if (
            ln.role is Role.OTHER
            and _heading_text(ln)
            and (ln.size, ln.bold_all, ln.caps) in signature
        ):
            ln.role, ln.conf = Role.SECTION_HEADING, 0.9


def _has_date(text: str) -> bool:
    return len(text) <= DATE_MAX and bool(_DATE.search(text))


def _label_body(lines: list[_Line], first_heading: int, left: float, right: float) -> None:
    previous: _Line | None = None
    bullet_x: float | None = None
    for ln in lines[first_heading + 1 :]:
        if ln.role is Role.SECTION_HEADING:
            previous, bullet_x = None, None
            continue
        text = ln.text.strip()
        in_list = previous is not None and previous.role in (Role.BULLET, Role.BULLET_CONT)
        if ln.glyph is not None:
            ln.role, ln.conf = Role.BULLET, 0.95
            bullet_x = ln.x0
        elif ln.right:
            ln.role = Role.ENTRY_ROW
            ln.conf = 0.9 if _has_date(jx.join_spans(ln.right)) else 0.8
            bullet_x = None
        elif in_list and bullet_x is not None and ln.x0 >= bullet_x - INDENT_TOLERANCE:
            ln.role, ln.conf = Role.BULLET_CONT, 0.85
        elif _LABEL.match(text) and (ln.bold_led or _words(text.split(":")[0]) <= 4):
            ln.role, ln.conf = Role.SKILLS_ROW, 0.8 if ln.bold_led else 0.65
            bullet_x = None
        elif ln.bold_led and (ln.bold_all or len(ln.spans) > 1) and _words(text) <= 14:
            ln.role, ln.conf = Role.ENTRY_ROW, 0.75
            bullet_x = None
        elif ln.italic_all and previous is not None and previous.role is Role.ENTRY_ROW:
            ln.role, ln.conf = Role.ENTRY_ROW, 0.75
        elif (
            previous is not None
            and previous.role is Role.ENTRY_ROW
            and ln.x0 <= left + INDENT_TOLERANCE
            and _words(text) <= SUBROW_WORDS
            and not text.endswith(".")
        ):
            # a short line at the margin right under an entry row: the entry's next row (a
            # tech list, a degree note), not a bullet. Unsure, so it is reported as ambiguous.
            ln.role, ln.conf = Role.ENTRY_ROW, 0.65
        elif in_list and bullet_x is not None and ln.x0 >= left - INDENT_TOLERANCE:
            ln.role, ln.conf = Role.BULLET_CONT, 0.6  # not indented like the bullet's text
        else:
            ln.role, ln.conf = Role.PARAGRAPH, 0.6
            bullet_x = None
        previous = ln


# ------------------------------------------------------------------ assembly


@dataclass
class _Row:
    line: _Line
    left: str
    right: str
    url: str | None


@dataclass
class _Entry:
    id: str
    rows: list[_Row] = field(default_factory=list)
    children: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Section:
    n: int
    title: str
    type: SectionType
    nodes: list[_Entry | dict[str, Any]] = field(default_factory=list)


def _type_of(title: str) -> SectionType:
    found = section_type_for_heading(title)
    return found if found is not None else "custom"


def _signature(row: _Row) -> tuple[bool, bool]:
    ln = row.line
    return ln.bold_led, ln.italic_all


def _starts_entry(entry: _Entry | None, row: _Row) -> bool:
    if entry is None or entry.children or len(entry.rows) >= MAX_ENTRY_ROWS:
        return True
    first, last = _signature(entry.rows[0]), _signature(entry.rows[-1])
    sig = _signature(row)
    if sig == last:  # the same look as the row before: a date says it is another entry
        has_date = any(_has_date(r.right) for r in entry.rows)
        return _has_date(row.right) and has_date
    return sig == first


class _Assembler:
    def __init__(self, model: PageModel, lines: list[_Line], left: float, right: float) -> None:
        self.model = model
        self.lines = lines
        self.ctx = jx.Ctx(
            [(ln.page, ln.line) for ln in lines], [],
            [(p.number, link) for p in model.pages for link in p.links], left, right,
            chars={p.number: p.chars for p in model.pages},
        )  # fmt: skip
        self.left, self.right = left, right
        self.hints: dict[str, Any] = {}

    # -- text helpers

    def runs(self, ln: _Line, *, cont: bool = False) -> list[dict[str, Any]]:
        return jx.runs_of(self.ctx, ln.page, ln.line, ln.spans, lead_space=cont)

    def wraps(self, previous: _Line, ln: _Line) -> bool:
        ran = previous.line.x1 >= self.right - WRAP_SLACK * (self.right - self.left)
        if previous.page != ln.page:
            return ran
        step = ln.line.baseline - previous.line.baseline
        return ran and 0 < step <= PARAGRAPH_STEP * ln.size

    # -- sections

    def section(self, n: int, heading: _Line, body: list[_Line]) -> _Section:
        title = jx.join_spans(heading.spans).strip()
        if jx.is_capitals(title):
            title = jx.title_case(title.upper())
        sec = _Section(n, title, _type_of(title))
        self.ctx.used.add(heading.i)
        if sec.type == "skills":
            self.skills(sec, body)
        else:
            self.entries(sec, body)
        return sec

    def skills(self, sec: _Section, body: list[_Line]) -> None:
        rows: list[dict[str, Any]] = []
        for ln in body:
            self.ctx.used.add(ln.i)
            if ln.glyph is not None:
                self.hints.setdefault("glyph", ln.glyph)
            text = ln.text.strip()
            m = _LABEL.match(text)
            if m and (ln.bold_led or _words(m.group("label")) <= 5):
                rows.append({"label": m.group("label").strip(), "suffix": m.group("suffix"),
                             "rest": m.group("rest"), "bold": ln.bold_led})  # fmt: skip
            elif rows:
                rows[-1]["rest"] += " " + text
            else:
                rows.append({"label": "", "suffix": "", "rest": text, "bold": False})
        for k, row in enumerate(rows, start=1):
            rest = row["rest"].strip()
            sep = next((x for x in (" | ", " · ", "; ") if x in rest), ", ")
            if row["label"]:
                self.hints.setdefault("label_bold", row["bold"])
                self.hints.setdefault("label_suffix", ":" if row["suffix"] == ":" else " -")
            self.hints.setdefault("separator", sep if sep in (", ", " | ", " · ") else ", ")
            parts = jx.split_items(rest) if sep == ", " else rest.split(sep.strip())
            items = [t.strip() for t in parts if t.strip()]
            node: dict[str, Any] = {"id": f"s{sec.n}.r{k}", "kind": "skills_row", "items": items}
            if row["label"]:
                node["fields"] = {"label": row["label"]}
            sec.nodes.append(node)

    def entries(self, sec: _Section, body: list[_Line]) -> None:
        entry: _Entry | None = None
        bullet: dict[str, Any] | None = None
        paragraph: dict[str, Any] | None = None
        previous: _Line | None = None
        counts = Counter[str]()

        def container() -> list[Any]:
            return entry.children if entry is not None else sec.nodes

        def new_id(kind: str) -> str:
            counts[kind] += 1
            prefix = entry.id if entry is not None else f"s{sec.n}"
            return f"{prefix}.{kind}{counts[kind] if entry is None else len(entry.children) + 1}"

        for ln in body:
            self.ctx.used.add(ln.i)
            role = ln.role
            if role is Role.BULLET_CONT and bullet is None and paragraph is None:
                role = Role.PARAGRAPH
            if role is Role.BULLET:
                self.hints.setdefault("glyph", ln.glyph)
                bullet = {"id": new_id("b"), "kind": "bullet", "runs": self.runs(ln)}
                container().append(bullet)
                paragraph = None
            elif role is Role.BULLET_CONT and bullet is not None:
                bullet["runs"] += self.runs(ln, cont=True)
            elif role is Role.ENTRY_ROW:
                left = jx.join_spans(ln.left).strip()
                right = jx.join_spans(ln.right).strip()
                url = next(
                    (
                        u
                        for sp in ln.left
                        if (u := jx.link_over(self.ctx, ln.page, sp.x0, sp.x1, sp))
                    ),
                    None,
                )
                row = _Row(ln, left, right, url)
                if _starts_entry(entry, row):
                    counts.clear()
                    n = sum(isinstance(x, _Entry) for x in sec.nodes) + 1
                    entry = _Entry(f"s{sec.n}.e{n}")
                    sec.nodes.append(entry)
                assert entry is not None
                entry.rows.append(row)
                bullet = paragraph = None
            elif role is Role.SKILLS_ROW and bullet is not None and previous is not None:
                bullet["runs"] += self.runs(ln, cont=True)  # "Label: text" inside a bullet
            else:  # a plain line
                if paragraph is not None and previous is not None and self.wraps(previous, ln):
                    paragraph["runs"] += self.runs(ln, cont=True)
                elif sec.type in ("summary", "custom") and entry is None:
                    count = sum(
                        1 for x in sec.nodes if isinstance(x, dict) and x["kind"] == "paragraph"
                    )
                    paragraph = {"id": f"s{sec.n}.p{count + 1}", "kind": "paragraph",
                                 "runs": self.runs(ln)}  # fmt: skip
                    sec.nodes.append(paragraph)
                    bullet = None
                else:  # text under an entry with no bullet glyph is a bullet without one
                    bullet = {"id": new_id("b"), "kind": "bullet", "runs": self.runs(ln)}
                    container().append(bullet)
                    paragraph = None
            previous = ln
        for node in sec.nodes:
            for target in node.children if isinstance(node, _Entry) else [node]:
                if isinstance(target, dict) and "runs" in target:
                    target["runs"] = jx.merge_runs(target["runs"])


# ------------------------------------------------------------------ entry fields


def _score(text: str, stype: str) -> int:
    """Positive: reads like a job title or degree; negative: like an organisation."""
    tokens = [t.strip(".,()").lower() for t in re.split(r"[\s/&,\-]+", text)]
    title = sum(t in _TITLE_WORDS or t in _DEGREE_WORDS for t in tokens)
    org = sum(t in _ORG_WORDS or t + "." in _ORG_WORDS for t in tokens)
    return title - org


def _right_class(text: str) -> str:
    if _has_date(text):
        return "dates"
    if _LOCATION.match(text) and len(text) <= LOCATION_MAX:
        return "location"
    return "other"


def _plan(entries: list[_Entry], stype: SectionType) -> list[tuple[str, str]]:
    """For each row position, the (left field, right field) every entry of the section uses."""
    depth = min(MAX_ENTRY_ROWS, max(len(e.rows) for e in entries))
    left = [""] * depth
    scores = [
        sum(_score(e.rows[k].left, stype) for e in entries if len(e.rows) > k) for k in range(depth)
    ]
    if depth == 1:
        left[0] = "title" if scores[0] >= 0 or stype == "projects" else "org"
    else:
        default = ("org", "title") if stype == "education" else ("title", "org")
        if scores[0] > scores[1]:
            pair = ("title", "org")
        elif scores[0] < scores[1]:
            pair = ("org", "title")
        else:
            pair = default
        left[0], left[1] = pair
        for k in range(2, depth):
            left[k] = "subtitle"
    if stype == "projects":
        for k in range(1, depth):
            left[k] = "items"
    right = [""] * depth
    taken: set[str] = set()
    for k in range(depth):
        votes = Counter(
            _right_class(e.rows[k].right) for e in entries if len(e.rows) > k and e.rows[k].right
        )
        if not votes:
            continue
        order = ["dates", "location", "other"]
        best = max(order, key=lambda c: (votes[c], -order.index(c)))
        choice = {"dates": "dates", "location": "location",
                  "other": "items" if stype == "projects" else "subtitle"}[best]  # fmt: skip
        if choice in taken:
            choice = next((c for c in ("location", "dates", "subtitle") if c not in taken), choice)
        right[k] = choice
        taken.add(choice)
    return list(zip(left, right, strict=True))


def _tech(text: str) -> list[str] | None:
    parts = [
        t.strip() for t in (re.split(r"\s*\|\s*", text) if "|" in text else jx.split_items(text))
    ]
    parts = [p for p in parts if p]
    return parts if parts and all(len(p) <= ITEM_MAX for p in parts) else None


def _fill(entries: list[_Entry], stype: SectionType, hints: dict[str, Any]) -> None:
    """Writes `fields`/`items` on each entry (as `_fields`/`_items`) from the section's plan."""
    if not entries:
        return
    plan = _plan(entries, stype)
    hints.setdefault("entry_rows", {})[stype] = [
        {"left": {"fields": [lf]}, "right": {"fields": [rf]} if rf else None} for lf, rf in plan
    ]
    for e in entries:
        fields: dict[str, str] = {}
        items: list[str] = []

        def put(
            name: str, text: str, fields: dict[str, str] = fields, items: list[str] = items
        ) -> None:
            if not text:
                return
            if name == "items":
                tech = _tech(text)
                if tech is not None and not items:
                    items.extend(tech)
                    return
                name = "subtitle"
            fields[name] = f"{fields[name]} | {text}" if name in fields else text

        for k, row in enumerate(e.rows):
            lf, rf = plan[min(k, len(plan) - 1)]
            if stype == "projects" and k == 0 and " | " in row.left:
                title, _, tech = row.left.partition(" | ")
                put("title", title.strip())
                put("items", tech.strip())
            else:
                put(lf, row.left)
            put(rf or "subtitle", row.right)
            if row.url and k == 0 and "url" not in fields:
                fields["url"] = row.url
        e.fields = fields  # type: ignore[attr-defined]
        e.items = items  # type: ignore[attr-defined]


# ------------------------------------------------------------------ the entry point


def _tree_chars(node: Any, out: Counter[str]) -> None:
    """The node's non-space characters, lower-cased: a heading read in capitals is stored in
    title case and rendered back in capitals by the style (`heading.case`), so case isn't text."""
    for key, text in node.fields.items():
        if key not in ("type", "url"):  # kinds and link targets aren't page text
            out.update(c.lower() for c in text if not c.isspace())
    for run in node.runs:
        out.update(c.lower() for c in run.text if not c.isspace())
    for item in node.items:
        out.update(c.lower() for c in item if not c.isspace())
    for child in node.children:
        _tree_chars(child, out)


def extract_content(model: PageModel, overrides: Mapping[int, Role] | None = None) -> ContentResult:
    """The tree and report for `model`. `overrides` maps a line index to a role the caller
    settled for an ambiguous line (M2-T4); every other role comes from the rules."""
    icons = sum(p.icon_glyphs for p in model.pages)
    right_edge = max((ln.x1 for p in model.pages for ln in p.lines), default=0.0)
    lines = _features(model, right_edge)
    if len(lines) < 3:
        return _failed(lines, icons, ["too little text"])
    body = _body_size(lines)
    rules = _rules(model)
    lines[0].role, lines[0].conf = Role.NAME, 0.9
    _label_headings(lines, body, rules)
    headings = [ln.i for ln in lines if ln.role is Role.SECTION_HEADING]
    first = headings[0] if headings else _contact_end(lines)
    for ln in lines[1:first]:
        ln.role, ln.conf = Role.CONTACT, 0.8
    for index, role in (overrides or {}).items():
        if 0 <= index < len(lines):
            lines[index].role, lines[index].conf = role, 1.0
    headings = [ln.i for ln in lines if ln.role is Role.SECTION_HEADING]
    if overrides:
        first = headings[0] if headings else first
    left = _left_edge(lines)
    _label_body(lines, first - 1, left, right_edge)
    for ln in lines:
        if overrides and ln.i in overrides:
            ln.role, ln.conf = overrides[ln.i], 1.0
    asm = _Assembler(model, lines, left, right_edge)
    header, header_style = jx.read_header(asm.ctx, first, model.pages[0].width)
    sections: list[_Section] = []
    for n, start in enumerate(headings, start=1):
        end = headings[n] if n < len(headings) else len(lines)
        sections.append(asm.section(n, lines[start], lines[start + 1 : end]))
    nodes: list[dict[str, Any]] = []
    for sec in sections:
        entries = [x for x in sec.nodes if isinstance(x, _Entry)]
        _fill(entries, sec.type, asm.hints)
        children: list[dict[str, Any]] = []
        for x in sec.nodes:
            if isinstance(x, _Entry):
                node: dict[str, Any] = {"id": x.id, "kind": "entry", "fields": x.fields,  # type: ignore[attr-defined]
                                        "children": x.children}  # fmt: skip
                if x.items:  # type: ignore[attr-defined]
                    node["items"] = x.items  # type: ignore[attr-defined]
                children.append(node)
            else:
                children.append(x)
        nodes.append({"id": f"s{sec.n}", "kind": "section",
                      "fields": {"type": sec.type, "title": sec.title},
                      "children": children})  # fmt: skip
    asm.hints["header"] = header_style
    try:
        tree = ContentTree.model_validate(
            {"root": {"id": "doc", "kind": "document", "children": [header, *nodes]}}
        )
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        return _failed(lines, icons, [f"the tree isn't valid: {reason}"], asm.hints)
    return _report(tree, lines, asm, icons)


def _contact_end(lines: list[_Line]) -> int:
    """With no headings: the header is the name and the contact-looking lines after it."""
    k = 1
    while k < len(lines) and (
        _EMAIL.search(lines[k].text) or _PHONE.search(lines[k].text) or _URL.search(lines[k].text)
    ):
        k += 1
    return k


def _left_edge(lines: list[_Line]) -> float:
    xs = sorted(round(ln.x0) for ln in lines if len(ln.text) > 25 and ln.glyph is None)
    return float(xs[len(xs) // 10]) if xs else min(ln.x0 for ln in lines)


def _report(tree: ContentTree, lines: list[_Line], asm: _Assembler, icons: int) -> ContentResult:
    page = Counter[str]()
    for ln in lines:
        page.update(c.lower() for c in ln.line.text if not c.isspace())
    held = Counter[str]()
    _tree_chars(tree.root, held)
    missing = page - held
    extra = held - page
    for ch in list(missing):  # glyphs and separators the style reproduces
        if ch in EXEMPT:
            del missing[ch]
    allowed = _allowed_punctuation(tree)
    for ch, n in allowed.items():
        if ch in missing:
            missing[ch] = max(0, missing[ch] - n)
    missing = +missing
    unplaced = [ln.i for ln in lines if ln.i not in asm.ctx.used]
    problems = []
    if unplaced:
        problems.append(f"{len(unplaced)} line(s) no node holds")
    if missing:
        problems.append(f"{sum(missing.values())} character(s) on the page are in no node")
    if extra:
        problems.append(f"{sum(extra.values())} character(s) in the tree are not on the page")
    private = sum(n for ch, n in held.items() if 0xE000 <= ord(ch) <= 0xF8FF)
    if private:  # icon-font glyphs that did map to text: the fonts can't show them
        problems.append(f"{private} private-use character(s) in the text (icon font glyphs)")
    roles = Counter(ln.role.value for ln in lines)
    report = ContentReport(
        ok=not problems, lines=len(lines), roles=dict(roles),
        ambiguous=[ln.i for ln in lines if ln.conf < CONFIDENT], unplaced=unplaced,
        missing_chars=sum(missing.values()), extra_chars=sum(extra.values()),
        icon_glyphs=icons, problems=problems, hints=asm.hints,
    )  # fmt: skip
    return ContentResult(tree=tree, report=report)


def _allowed_punctuation(tree: ContentTree) -> Counter[str]:
    """Label colons and item separators the style reproduces, as many as the tree implies."""
    out = Counter[str]()
    stack = [tree.root]
    while stack:
        node = stack.pop()
        stack.extend(node.children)
        if node.kind == "skills_row":
            out[":"] += 1
            out["-"] += 1
            out[","] += max(0, len(node.items) - 1)
            out[";"] += max(0, len(node.items) - 1)
        elif node.kind == "entry" and node.items:
            out[","] += max(0, len(node.items) - 1)
        elif node.kind == "contact":
            out[","] += 1
    return out


def _failed(
    lines: list[_Line], icons: int, problems: list[str], hints: dict[str, Any] | None = None
) -> ContentResult:
    report = ContentReport(
        ok=False, lines=len(lines), roles=dict(Counter(ln.role.value for ln in lines)),
        ambiguous=[ln.i for ln in lines if ln.conf < CONFIDENT], unplaced=[ln.i for ln in lines],
        missing_chars=0, extra_chars=0, icon_glyphs=icons, problems=problems, hints=hints or {},
    )  # fmt: skip
    return ContentResult(tree=None, report=report)


__all__ = ["CONFIDENT", "ContentReport", "ContentResult", "Role", "extract_content"]

"""Document model (docs/DOCUMENT_MODEL.md): content tree, style spec, versions, ops, changes.

Every model is frozen and rejects unknown keys. A `ContentTree` validates its own structure
(which kinds may contain which, unique ids, per-kind fields), so any tree that exists is a valid
tree; `apply.py` builds new trees through these models and can't produce an invalid one.
Bounds and the shapes the spec leaves open are recorded in D-49.
"""

import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from shortlist.docmodel.kinds import SECTION_TYPES
from shortlist.docmodel.palette import PaletteColor
from shortlist.docmodel.rawtex import raw_latex_problem

_MODEL = ConfigDict(extra="forbid", frozen=True)

NodeKind = Literal[
    "document", "header", "contact", "section", "entry", "bullet", "paragraph", "skills_row", "raw"
]
ContactType = Literal["email", "phone", "location", "link", "text"]
EntryField = Literal["title", "org", "location", "dates", "subtitle", "url"]
NodeId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.\-]+$", max_length=64)]

# Which fields each kind may carry (DOCUMENT_MODEL.md → Kinds and fields), and which it must.
FIELDS_ALLOWED: dict[str, frozenset[str]] = {
    "document": frozenset(),
    "header": frozenset({"name"}),
    "contact": frozenset({"type", "text", "url"}),
    "section": frozenset({"title", "type", "list"}),
    "entry": frozenset({"title", "org", "location", "dates", "subtitle", "url", "list"}),
    "bullet": frozenset(),
    "paragraph": frozenset(),
    "skills_row": frozenset({"label"}),
    "raw": frozenset(),
}
FIELDS_REQUIRED: dict[str, frozenset[str]] = {
    "header": frozenset({"name"}),
    "contact": frozenset({"type", "text"}),
    "section": frozenset({"title", "type"}),
}
# Which kinds each kind may contain. Every container also accepts `raw` (Parsing contract).
CHILDREN_ALLOWED: dict[str, frozenset[str]] = {
    "document": frozenset({"header", "section", "raw"}),
    "header": frozenset({"contact", "raw"}),
    "section": frozenset({"entry", "bullet", "paragraph", "skills_row", "raw"}),
    "entry": frozenset({"bullet", "raw"}),
    "contact": frozenset(),
    "bullet": frozenset(),
    "paragraph": frozenset(),
    "skills_row": frozenset(),
    "raw": frozenset(),
}
TEXT_KINDS = frozenset({"bullet", "paragraph"})  # kinds that carry `runs`
# The text fields a user may style as a whole (FieldStyle; DOCUMENT_MODEL.md → Content tree).
STYLED_FIELDS: dict[str, frozenset[str]] = {
    "header": frozenset({"name"}),
    "contact": frozenset({"text"}),
    "section": frozenset({"title"}),
    "entry": frozenset({"title", "org", "location", "dates", "subtitle"}),
    "skills_row": frozenset({"label"}),
}
ITEM_KINDS = frozenset({"skills_row", "entry"})  # kinds that carry `items`
CONTACT_TYPES = frozenset({"email", "phone", "location", "link", "text"})
PARAGRAPH_SECTIONS = frozenset({"summary", "custom"})  # DOCUMENT_MODEL.md: paragraph parents
LIST_NUMBER = "number"  # fields["list"] on an entry or section: numbered bullets

# Characters no stored text may contain (D-50): C0 controls and DEL, C1 controls and lone
# surrogates. LaTeX can't typeset them (adapters/escape.py refuses them too). Line breaks,
# tabs and NEL are allowed; the adapter turns them into spaces.
TEXT_MAX = 2000  # one run
FIELD_MAX = 300  # one field value
ITEM_MAX = 100  # one skills/tech item
LATEX_MAX = 20000  # one raw node


def _range(lo: int, hi: int) -> str:
    return re.escape(chr(lo)) + "-" + re.escape(chr(hi))


_UNSAFE = re.compile(
    "["
    + _range(0x00, 0x08)
    + _range(0x0E, 0x1F)
    + _range(0x7F, 0x84)
    + _range(0x86, 0x9F)
    + _range(0xD800, 0xDFFF)
    + "]"
)


_MARKER = re.compile(r"%@(?:n|begin|end):")
_ODD_BREAKS = re.compile("[" + "".join(map(chr, (0x0B, 0x0C, 0x0D, 0x85, 0x2028, 0x2029))) + "]")


def check_latex(value: str, where: str, limit: int, *, preamble: bool = False) -> None:
    """Raw LaTeX: the text rules, no node markers (they would spoof the line map), and
    newlines as the only line breaks (TeX and the line map must count lines alike), and only
    the commands the allow-list in `rawtex.py` permits."""
    check_text(value, where, limit)
    if _MARKER.search(value):
        raise ValueError(f"{where}: contains a node marker comment (%@n:, %@begin:, %@end:)")
    if _ODD_BREAKS.search(value):
        raise ValueError(f"{where}: line breaks must be plain newlines")
    if problem := raw_latex_problem(value, preamble=preamble):  # D-55
        raise ValueError(f"{where}: {problem}")


def check_text(value: str, where: str, limit: int) -> None:
    """Raise ValueError if `value` is too long or holds a character LaTeX can't typeset."""
    if len(value) > limit:
        raise ValueError(f"{where}: longer than {limit} characters")
    if bad := _UNSAFE.search(value):
        raise ValueError(f"{where}: control character U+{ord(bad.group()):04X}")


class Run(BaseModel):
    """An inline text run."""

    model_config = _MODEL

    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: PaletteColor | None = None  # None: the document's text colour
    url: str | None = None

    @model_validator(mode="after")
    def _safe(self) -> "Run":
        check_text(self.text, "run text", TEXT_MAX)
        if self.url is not None:
            check_text(self.url, "run url", FIELD_MAX)
        return self


class FieldStyle(BaseModel):
    """How one text field looks on top of the template. `None` keeps the template's look; `False`
    turns off a bold or italic the template would add."""

    model_config = _MODEL

    bold: bool | None = None
    italic: bool | None = None
    underline: bool = False
    color: PaletteColor | None = None

    def is_default(self) -> bool:
        return self == FieldStyle()


class Node(BaseModel):
    model_config = _MODEL

    id: NodeId
    kind: NodeKind
    fields: dict[str, str] = {}
    runs: list[Run] = []
    items: list[str] = []
    latex: str | None = None
    children: list["Node"] = []
    hidden: bool = False
    pinned: bool = False
    origin: Literal["upload", "tailor", "user"] = "upload"
    evidence: list[str] = []
    field_styles: dict[str, FieldStyle] = {}  # the user's look per text field (STYLED_FIELDS)

    @model_validator(mode="after")
    def _per_kind(self) -> "Node":
        allowed = FIELDS_ALLOWED[self.kind]
        if extra := set(self.fields) - allowed:
            raise ValueError(f"{self.kind} {self.id}: fields not allowed: {sorted(extra)}")
        if missing := FIELDS_REQUIRED.get(self.kind, frozenset()) - set(self.fields):
            raise ValueError(f"{self.kind} {self.id}: missing fields: {sorted(missing)}")
        if self.kind == "contact" and self.fields["type"] not in CONTACT_TYPES:
            raise ValueError(f"contact {self.id}: unknown type {self.fields['type']!r}")
        if self.fields.get("list", LIST_NUMBER) != LIST_NUMBER:
            raise ValueError(f"{self.kind} {self.id}: list must be {LIST_NUMBER!r} or absent")
        if self.kind == "section" and self.fields["type"] not in SECTION_TYPES:
            raise ValueError(f"section {self.id}: unknown type {self.fields['type']!r}")
        if self.runs and self.kind not in TEXT_KINDS:
            raise ValueError(f"{self.kind} {self.id}: only bullets and paragraphs have runs")
        if self.items and self.kind not in ITEM_KINDS:
            raise ValueError(f"{self.kind} {self.id}: only skills rows and entries have items")
        if bad_styles := set(self.field_styles) - STYLED_FIELDS.get(self.kind, frozenset()):
            raise ValueError(f"{self.kind} {self.id}: can't style fields {sorted(bad_styles)}")
        if any(st.is_default() for st in self.field_styles.values()):
            raise ValueError(f"{self.kind} {self.id}: a default field style isn't stored")
        if (self.latex is not None) != (self.kind == "raw"):
            raise ValueError(
                f"{self.kind} {self.id}: latex is required on raw nodes and only there"
            )
        bad = {child.kind for child in self.children} - CHILDREN_ALLOWED[self.kind]
        if bad:
            raise ValueError(f"{self.kind} {self.id}: can't contain {sorted(bad)}")
        for key, value in self.fields.items():
            check_text(value, f"{self.id}.{key}", FIELD_MAX)
        for item in self.items:
            check_text(item, f"{self.id} item", ITEM_MAX)
        if self.latex is not None:
            check_latex(self.latex, f"{self.id} latex", LATEX_MAX)
        return self


class ContentTree(BaseModel):
    model_config = _MODEL

    root: Node

    @model_validator(mode="after")
    def _structure(self) -> "ContentTree":
        if self.root.kind != "document":
            raise ValueError("the root must be a document node")
        headers = [c for c in self.root.children if c.kind == "header"]
        if len(headers) != 1 or self.root.children[0].kind != "header":
            raise ValueError("a document has exactly one header, and it comes first")
        seen: set[str] = set()
        stack: list[tuple[Node, Node | None]] = [(self.root, None)]
        while stack:
            node, parent = stack.pop()
            if node.id in seen:
                raise ValueError(f"duplicate node id {node.id!r}")
            seen.add(node.id)
            if node.kind == "skills_row" and (
                parent is None or parent.fields.get("type") != "skills"
            ):
                raise ValueError(f"skills_row {node.id} must be in a skills section")
            if node.kind == "paragraph" and (
                parent is None or parent.fields.get("type") not in PARAGRAPH_SECTIONS
            ):
                raise ValueError(f"paragraph {node.id} must be in a summary or custom section")
            stack.extend((child, node) for child in reversed(node.children))
        return self


# --------------------------------------------------------------------------- style spec

Hex = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
FontId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9\-]*$", max_length=64)]


class FontRef(BaseModel):
    model_config = _MODEL

    family: FontId  # id from backend/fonts/fonts.yaml (M1-T2)
    original_name: str | None = None
    match: Literal["exact", "metric", "closest", "chosen"]


class Slot(BaseModel):
    """One side of one entry row."""

    model_config = _MODEL

    fields: Annotated[
        list[Literal["title", "org", "location", "dates", "subtitle", "items"]], Field(min_length=1)
    ]
    separator: Annotated[str, Field(max_length=8)] = ", "
    bold: bool = False
    italic: bool = False
    smallcaps: bool = False
    size_pt: Annotated[float, Field(ge=6, le=16)] | None = None


class EntryRow(BaseModel):
    model_config = _MODEL

    left: Slot
    right: Slot | None = None  # right-aligned (usually dates or location)


Margin = Annotated[float, Field(ge=18, le=72)]


class Margins(BaseModel):
    model_config = _MODEL

    top: Margin
    bottom: Margin
    left: Margin
    right: Margin


class PageSpec(BaseModel):
    model_config = _MODEL

    size: Literal["letter", "a4"]
    margins_pt: Margins


class FontSpec(BaseModel):
    model_config = _MODEL

    body: FontRef
    heading: FontRef
    name: FontRef
    base_size_pt: Annotated[float, Field(ge=8, le=13)]
    name_size_pt: Annotated[float, Field(ge=10, le=36)]
    heading_size_pt: Annotated[float, Field(ge=8, le=20)]


class ColorSpec(BaseModel):
    model_config = _MODEL

    text: Hex = "#000000"
    heading: Hex = "#000000"
    rule: Hex = "#000000"
    link: Hex = "#000000"


class HeaderSpec(BaseModel):
    model_config = _MODEL

    align: Literal["center", "left"] = "center"
    name_bold: bool = True
    name_smallcaps: bool = False
    contact_separator: Annotated[str, Field(max_length=8)] = " | "
    contact_lines: Literal[1, 2] = 1


class HeadingSpec(BaseModel):
    model_config = _MODEL

    case: Literal["upper", "title", "smallcaps", "as_is"] = "as_is"
    bold: bool = True
    rule: Literal["none", "below", "above"] = "none"
    rule_weight_pt: Annotated[float, Field(ge=0, le=3)] = 0.4
    space_before_pt: Annotated[float, Field(ge=0, le=24)] = 6
    space_after_pt: Annotated[float, Field(ge=0, le=24)] = 3


class BulletSpec(BaseModel):
    model_config = _MODEL

    glyph: Literal["•", "–", "◦", "▪", "none"] = "•"  # noqa: RUF001 - real glyphs
    indent_pt: Annotated[float, Field(ge=0, le=36)] = 10
    item_sep_pt: Annotated[float, Field(ge=0, le=12)] = 0
    size_pt: Annotated[float, Field(ge=6, le=13)] | None = None
    bold_keywords: bool = False


class SkillsSpec(BaseModel):
    model_config = _MODEL

    label_bold: bool = True
    label_suffix: Annotated[str, Field(max_length=3)] = ":"
    separator: Literal[", ", " | ", " · "] = ", "


class LinkSpec(BaseModel):
    model_config = _MODEL

    style: Literal["plain", "underline", "colored"] = "plain"
    show_protocol: bool = False


class SpacingSpec(BaseModel):
    model_config = _MODEL

    line_spread: Annotated[float, Field(ge=0.8, le=1.5)] = 1.0
    section_gap_pt: Annotated[float, Field(ge=0, le=24)] = 6
    entry_gap_pt: Annotated[float, Field(ge=0, le=18)] = 3


AdapterId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$", max_length=32)]


class StyleSpec(BaseModel):
    model_config = _MODEL

    adapter: AdapterId
    adapter_params: dict[str, JsonValue] = {}  # validated by the adapter's params model
    page: PageSpec
    fonts: FontSpec
    colors: ColorSpec = ColorSpec()
    header: HeaderSpec = HeaderSpec()
    heading: HeadingSpec = HeadingSpec()
    entry_rows: Annotated[list[EntryRow], Field(min_length=1, max_length=3)]
    bullets: BulletSpec = BulletSpec()
    skills: SkillsSpec = SkillsSpec()
    links: LinkSpec = LinkSpec()
    spacing: SpacingSpec = SpacingSpec()
    raw_preamble: str | None = None

    @model_validator(mode="after")
    def _safe_preamble(self) -> "StyleSpec":
        if self.raw_preamble is not None:
            check_latex(self.raw_preamble, "raw_preamble", LATEX_MAX, preamble=True)
        return self


# --------------------------------------------------------------------------- changes, versions

OpName = Literal[
    "rewrite_bullet", "add_bullet", "move", "hide", "rewrite_skills_row", "rewrite_tech",
    "rewrite_summary", "suggest", "rewrite_headline",
]  # fmt: skip


class Change(BaseModel):
    """One AI change carried by a version (DOCUMENT_MODEL.md → Change tracking). See D-49."""

    model_config = _MODEL

    op_id: str
    op: OpName
    node_id: str | None
    before: JsonValue
    after: JsonValue
    cites: dict[str, list[str]] = {}
    reason: str
    status: Literal["pending", "accepted", "rejected"] = "pending"


class DocumentVersion(BaseModel):
    model_config = _MODEL

    schema_version: Literal[1] = 1  # bump + add an upgrader in docmodel/upgrade.py
    document_id: UUID
    resume_id: UUID
    kind: Literal["base", "tailored"]
    version: Annotated[int, Field(ge=0)]
    parent_version: Annotated[int, Field(ge=0)] | None
    tree: ContentTree
    style: StyleSpec
    created_by: Literal["ingest", "tailor", "studio"]
    run_id: UUID | None = None
    changes: list[Change] = []

    @model_validator(mode="after")
    def _lineage(self) -> "DocumentVersion":
        if (self.version == 0) != (self.parent_version is None):
            raise ValueError("version 0 has no parent; every later version has one")
        if self.parent_version is not None and self.parent_version >= self.version:
            raise ValueError("parent_version must be older than version")
        return self


# --------------------------------------------------------------------------- edit ops (tailoring)

SuggestionType = Literal["section_order", "add_section", "other"]


class EditOp(BaseModel):
    """An edit from the tailoring writer. No op can write a locked field (invariant 2)."""

    model_config = _MODEL

    op_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    op: OpName
    node_id: str | None = None
    parent_id: str | None = None  # add_bullet, move
    after_id: str | None = None  # add_bullet, move (None = first)
    text: str | None = None  # rewrite_bullet, add_bullet, rewrite_summary, rewrite_headline
    items: list[str] | None = None  # rewrite_skills_row, rewrite_tech
    cites: dict[str, list[str]] = {}  # "text" or item -> fact ids
    reason: Annotated[str, StringConstraints(max_length=140)]
    suggestion: dict[str, JsonValue] | None = None  # suggest only: {"type": ..., ...}


# --------------------------------------------------------------------------- studio ops (user)


class NewNode(BaseModel):
    """A node to insert. The server assigns ids (`n_<ulid>`) to it and its children."""

    model_config = _MODEL

    kind: NodeKind
    fields: dict[str, str] = {}
    runs: list[Run] = []
    items: list[str] = []
    latex: str | None = None
    children: list["NewNode"] = []


class MoveOp(BaseModel):
    model_config = _MODEL
    op: Literal["move"]
    node_id: str
    parent_id: str
    after_id: str | None = None


class EditFieldsOp(BaseModel):
    """Set fields (locked ones included: the user owns the document) and/or replace items."""

    model_config = _MODEL
    op: Literal["edit_fields"]
    node_id: str
    fields: dict[str, str] = {}
    items: list[str] | None = None
    styles: dict[str, FieldStyle] = {}  # a default style clears that field's style


class EditRunsOp(BaseModel):
    model_config = _MODEL
    op: Literal["edit_runs"]
    node_id: str
    runs: list[Run]


class InsertOp(BaseModel):
    model_config = _MODEL
    op: Literal["insert"]
    parent_id: str
    after_id: str | None = None
    node: NewNode


class DeleteOp(BaseModel):
    model_config = _MODEL
    op: Literal["delete"]
    node_id: str


class FlagOp(BaseModel):
    model_config = _MODEL
    op: Literal["hide", "unhide", "pin", "unpin"]
    node_id: str


class SetStyleOp(BaseModel):
    """A partial StyleSpec, deep-merged into the current one and then validated."""

    model_config = _MODEL
    op: Literal["set_style"]
    style: dict[str, JsonValue]


class SetAdapterOp(BaseModel):
    model_config = _MODEL
    op: Literal["set_adapter"]
    adapter: AdapterId


class ReplaceTexOp(BaseModel):
    model_config = _MODEL
    op: Literal["replace_tex"]
    tex: Annotated[str, StringConstraints(max_length=200_000)]


class ChangeDecisionOp(BaseModel):
    model_config = _MODEL
    op: Literal["accept_change", "reject_change"]
    op_id: str


StudioOp = Annotated[
    MoveOp
    | EditFieldsOp
    | EditRunsOp
    | InsertOp
    | DeleteOp
    | FlagOp
    | SetStyleOp
    | SetAdapterOp
    | ReplaceTexOp
    | ChangeDecisionOp,
    Field(discriminator="op"),
]

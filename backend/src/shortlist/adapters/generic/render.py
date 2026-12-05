"""The generic adapter (M2-T2, D-63; docs/DOCUMENT_MODEL.md → Adapters).

Single-column resumes that no known template matches (Tier B) render through `shortlist-generic`,
a class that takes every look decision from the StyleSpec. The body (header, sections, entries,
bullets, markers, escaping) is the same renderer Jake's adapter uses, so the code-pane parser
serves both. What differs is the preamble, and that entry cells are plain text: each cell's bold,
italic, small caps and size come from its `Slot` in the class, not from markup in the body.

Cell styles come from `style.entry_rows`; `adapter_params.entry_rows` changes only which fields a
section's rows show. Which StyleSpec fields change the output is `SUPPORTED_FIELDS`, each with a
test; `bullets.bold_keywords` is the one field with no LaTeX effect (it decides whether the edit
writer's `**term**` marks become bold runs, DOCUMENT_MODEL.md → Edit operations).
"""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from shortlist.adapters.base import RenderedTex, UnsupportedStyle, line_map
from shortlist.adapters.escape import escape_latex, href_display
from shortlist.adapters.generic.params import GenericParams
from shortlist.adapters.jakes import parse as jakes_parse
from shortlist.adapters.jakes.render import (
    BULLET,
    EN_DASH,
    SMALL_SQUARE,
    WHITE_BULLET,
    _family,
    _num,
    _Renderer,
    _rgb,
)
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import ContentTree, DocumentVersion, EntryRow, Node, Slot, StyleSpec

TEMPLATE_DIR = Path(__file__).parent
TEMPLATE = "template.tex.j2"
LEADING = 1.2  # baseline distance as a multiple of the font size, before `line_spread`
RULE_ABOVE_GAP_PT = 2  # gap under a rule above the heading

SUPPORTED_FIELDS = (
    "page.size", "page.margins_pt.top", "page.margins_pt.bottom", "page.margins_pt.left",
    "page.margins_pt.right", "fonts.body.family", "fonts.heading.family", "fonts.name.family",
    "fonts.base_size_pt", "fonts.name_size_pt", "fonts.heading_size_pt", "colors.text",
    "colors.heading", "colors.rule", "colors.link", "header.align", "header.name_bold",
    "header.name_smallcaps", "header.contact_separator", "header.contact_lines", "heading.case",
    "heading.bold", "heading.rule", "heading.rule_weight_pt", "heading.space_before_pt",
    "heading.space_after_pt", "entry_rows", "bullets.glyph", "bullets.indent_pt",
    "bullets.item_sep_pt", "bullets.size_pt", "skills.label_bold", "skills.label_suffix",
    "skills.separator", "links.style", "links.show_protocol", "spacing.line_spread",
    "spacing.section_gap_pt", "spacing.entry_gap_pt", "raw_preamble",
)  # fmt: skip

_BULLET_LABELS = {
    BULLET: r"\textbullet",
    EN_DASH: r"\textendash",
    WHITE_BULLET: r"$\circ$",
    SMALL_SQUARE: r"$\scriptscriptstyle\blacksquare$",
    "none": "",
}
_CELLS = (("a", "L"), ("a", "R"), ("b", "L"), ("b", "R"), ("c", "L"), ("c", "R"))


class _GenericRenderer(_Renderer):
    plain_cells = True
    list_options = "leftmargin=0pt, label={}"
    defines_num_list = False  # shortlist-generic.cls defines \resumeNumListStart

    def __init__(self, style: StyleSpec, params: GenericParams) -> None:
        super().__init__(style, params)
        self._header_lines = params.header_lines

    def line_breaks(self, count: int) -> set[int]:
        """Header lines as the original set them (a job title alone under the name), while the
        counts still add up to the contacts; otherwise the style's one or two lines."""
        if len(self._header_lines) > 1 and sum(self._header_lines) == count:
            starts, total = set(), 0
            for n in self._header_lines[:-1]:
                total += n
                starts.add(total)
            return starts
        return super().line_breaks(count)

    def layout(self, section_type: SectionType) -> str:
        return "subheading"

    def subheading(self, node: Node, rows: list[EntryRow]) -> list[str]:
        """Like Jake's, but a row with nothing in it is left out instead of printing a blank line:
        the rows that have text go one per `\\resumeEntryHead` / `\\resumeEntryRow{a|b|c}`, which
        keep each row's own cell styles (D-83). An entry with every row full, or every row
        empty, is printed as before."""
        pairs = [
            (self.slot(node, r.left, project=False), self.slot(node, r.right, project=False))
            for r in rows[:3]
        ]
        full = [bool(left or right) for left, right in pairs]
        if all(full) or not any(full):
            return super().subheading(node, rows)
        lines: list[str] = []
        for letter, (left, right), shown in zip("abc", pairs, full, strict=False):
            if shown:
                macro = "\\resumeEntryHead" if not lines else "\\resumeEntryRow"
                lines.append(f"    {macro}{{{letter}}}{{{left}}}{{{right}}}")
        return lines

    def url_text(self, url: str) -> str:
        if self.style.links.show_protocol:
            return escape_latex(url.strip().rstrip("/"))
        return href_display(url)

    def cell_format(self, slot: Slot) -> str:
        parts = []
        if slot.size_pt is not None:
            parts.append(f"\\slsetsize{{{_num(slot.size_pt)}}}{{{_num(slot.size_pt * LEADING)}}}")
        if slot.bold:
            parts.append("\\bfseries")
        if slot.italic:
            parts.append("\\itshape")
        if slot.smallcaps:
            family = _family(self.style.fonts.body.family)
            series = "bold" if slot.bold else "regular"
            if not family.has_smallcaps(series):
                raise UnsupportedStyle(
                    f"{family.name} has no {series} small caps for an entry row; "
                    "turn small caps off or pick a font that has them"
                )
            parts.append("\\scshape")
        return "".join(parts)

    def cells(self) -> list[dict[str, str]]:
        rows: list[EntryRow] = self.style.entry_rows
        out = []
        for index, (row, side) in enumerate(_CELLS):
            r = rows[index // 2] if index // 2 < len(rows) else None
            slot = None if r is None else (r.left if side == "L" else r.right)
            out.append({"name": row + side, "format": self.cell_format(slot) if slot else ""})
        return out


class GenericAdapter:
    id = "generic"
    tier = "generic"
    params_model = GenericParams

    def __init__(self) -> None:
        self._env = Environment(
            loader=FileSystemLoader(TEMPLATE_DIR),
            block_start_string="<%",
            block_end_string="%>",
            variable_start_string="<<",
            variable_end_string=">>",
            comment_start_string="<#",
            comment_end_string="#>",
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
            undefined=StrictUndefined,
            autoescape=False,  # noqa: S701 - LaTeX, not HTML; render.py escapes every value
        )

    def params(self, style: StyleSpec) -> GenericParams:
        return GenericParams.model_validate(style.adapter_params)

    def renderer(self, style: StyleSpec) -> _GenericRenderer:
        """The body renderer the code-pane parser reads LaTeX back through."""
        return _GenericRenderer(style, self.params(style))

    def render(self, tree: ContentTree, style: StyleSpec) -> RenderedTex:
        if style.adapter != self.id:
            raise UnsupportedStyle(f"style is for adapter {style.adapter!r}, not {self.id!r}")
        r = self.renderer(style)
        margins = style.page.margins_pt
        heading_format, heading_after = r.heading_format()
        body = r.body(tree)  # first: the preamble loads only what the body used
        spec = style.heading
        base = style.fonts.base_size_pt
        bullet_size = style.bullets.size_pt
        tex = self._env.get_template(TEMPLATE).render(
            paper="a4paper" if style.page.size == "a4" else "letterpaper",
            margins={k: _num(v) for k, v in margins.model_dump().items()},
            font_lines=r.font_lines(),
            needs_amssymb=style.bullets.glyph == SMALL_SQUARE,
            colors={k: _rgb(v) for k, v in style.colors.model_dump().items()},
            base_size=_num(base),
            base_leading=_num(base * LEADING),
            line_spread=_num(style.spacing.line_spread),
            item_sep=_num(style.bullets.item_sep_pt),
            entry_gap=_num(style.spacing.entry_gap_pt),
            bullet_indent=_num(style.bullets.indent_pt),
            bullet_label=_BULLET_LABELS[style.bullets.glyph],
            bullet_size=(
                ""
                if bullet_size is None
                else f"\\slsetsize{{{_num(bullet_size)}}}{{{_num(bullet_size * LEADING)}}}"
            ),
            cells=r.cells(),
            link_setup=(
                "\\hypersetup{colorlinks=true, urlcolor=sllink, linkcolor=sllink}"
                if style.links.style == "colored"
                else ""
            ),
            heading_format=heading_format,
            heading_shape="[block]" if spec.rule == "above" else "",
            heading_after=heading_after,
            heading_before=_num(style.spacing.section_gap_pt + spec.space_before_pt),
            heading_gap=_num(spec.space_after_pt),
            raw_preamble=style.raw_preamble or "",
            extra_preamble=r.extra_preamble(),
            body=body,
        )
        return RenderedTex(tex=tex, line_map=line_map(tex), spans=r.spans)

    def parse(self, tex: str, base: DocumentVersion) -> jakes_parse.ParseResult:
        """The code pane's edit read back against `base` (DOCUMENT_MODEL.md, Parsing contract).
        Raises `TexParseError` with a line and column."""
        return jakes_parse.parse(self, tex, base)

    def parse_tex(self, tex: str, base: DocumentVersion) -> tuple[ContentTree, StyleSpec]:
        """`parse` in the shape `docmodel.apply` takes for `replace_tex`."""
        result = self.parse(tex, base)
        return result.tree, result.style

    def assets(self, style: StyleSpec) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for ref in (style.fonts.body, style.fonts.heading, style.fonts.name):
            out.update(_family(ref.family).assets())
        return out

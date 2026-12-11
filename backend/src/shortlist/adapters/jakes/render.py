"""Jake's adapter, render half (M1-T3; docs/DOCUMENT_MODEL.md → Adapters, Rendering contract).

`render(tree, style)` produces Jake's template filled from the content tree. Python escapes every
piece of text (`adapters/escape.py`) and builds one line per node with its marker; the Jinja
template holds the preamble and Jake's macros. Same input, same bytes: no dates, no randomness,
no dependence on dict order beyond the tree's own order.

Which StyleSpec fields change the output is `SUPPORTED_FIELDS` (each has a test). The rest keep
Jake's fixed values; D-53 lists them.
"""

from math import ceil
from pathlib import Path
from typing import cast

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from shortlist.adapters.base import RenderedTex, UnsupportedStyle, line_map
from shortlist.adapters.escape import escape_latex, href_display, href_target, mailto_target
from shortlist.adapters.fontspec import font_declaration
from shortlist.adapters.jakes import extract as jakes_extract
from shortlist.adapters.jakes import parse as jakes_parse
from shortlist.adapters.jakes.params import JakesParams, RowParams
from shortlist.docmodel.fonts import FontFamily, catalogue
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import (
    LIST_NUMBER,
    ContentTree,
    DocumentVersion,
    EntryRow,
    Node,
    Run,
    Slot,
    StyleSpec,
)
from shortlist.docmodel.pagemodel import PageModel
from shortlist.docmodel.palette import PALETTE

TEMPLATE_DIR = Path(__file__).parent
TEMPLATE = "template.tex.j2"
FULLPAGE_MARGIN_BP = 72.0  # fullpage gives 1in margins. StyleSpec lengths are PDF points (bp, D-53)
# Leading ratios of the 11pt article class: \Huge 24.88/30, \large 12/14.
NAME_LEADING = 30 / 24.88
HEADING_LEADING = 14 / 12
NO_TEX_LIGATURES = "Ligatures=TeXOff"  # identity text: ' -- `` must print as typed

SUPPORTED_FIELDS = (
    "page.size", "page.margins_pt.top", "page.margins_pt.bottom", "page.margins_pt.left",
    "page.margins_pt.right", "fonts.body.family", "fonts.heading.family", "fonts.name.family",
    "fonts.base_size_pt", "fonts.name_size_pt", "fonts.heading_size_pt", "colors.text",
    "colors.heading", "colors.rule", "colors.link", "header.align", "header.name_bold",
    "header.name_smallcaps", "header.contact_separator", "header.contact_lines", "heading.case",
    "heading.bold", "heading.rule", "heading.rule_weight_pt", "bullets.glyph",
    "skills.label_bold", "skills.label_suffix", "skills.separator", "links.style",
    "spacing.line_spread",
)  # fmt: skip

BULLET, EN_DASH, WHITE_BULLET, SMALL_SQUARE = chr(0x2022), chr(0x2013), chr(0x25E6), chr(0x25AA)
_BULLET_OPTIONS = {
    BULLET: "",
    EN_DASH: r"[label=\textendash]",
    WHITE_BULLET: r"[label=$\circ$]",
    SMALL_SQUARE: r"[label=$\scriptscriptstyle\blacksquare$]",
    "none": "[label={}]",
}


RULE_ABOVE_GAP_PT = 2  # gap under a rule above the heading (Jake's has no rule above)
NUM_LIST_OPTIONS = r"label=\arabic*."  # a numbered list, otherwise as the item list


def _family(family_id: str) -> FontFamily:
    try:
        return catalogue().get(family_id)
    except KeyError as exc:
        raise UnsupportedStyle(f"font family {family_id!r} isn't bundled") from exc


def _num(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _sep(separator: str) -> str:
    """A separator as TeX: escaped, with `|` as Jake's math bar."""
    return escape_latex(separator).replace("|", "$|$")


# The article class options as PDF points (10pt, 10.95pt and 12pt TeX). Extracted sizes are
# medians rounded to 0.5 (REPLICA_ENGINE.md), so allow that much slack.
CLASS_SIZES_BP = ((9.963, "10pt"), (10.909, "11pt"), (11.955, "12pt"))
CLASS_SIZE_TOLERANCE_BP = 0.25


def _class_size(base: float) -> str:
    for size, option in CLASS_SIZES_BP:
        if abs(base - size) <= CLASS_SIZE_TOLERANCE_BP:
            return option
    raise UnsupportedStyle(f"Jake's adapter supports base sizes 10, 11 and 12 pt, not {base:g}")


class _Renderer:
    # Hooks the generic adapter overrides: its class styles the entry cells, so the body is plain.
    plain_cells = False  # entry cells carry no \textbf or \emph; the slot's own style does that
    list_options = "leftmargin=0.15in, label={}"  # paragraph and skills lists
    defines_num_list = True  # the class doesn't define \resumeNumListStart; the preamble must

    def __init__(self, style: StyleSpec, params: RowParams) -> None:
        self.style = style
        self.params = params
        self.spans: dict[str, tuple[int, int]] = {}
        # What the body used, so the preamble loads only that (unused: byte-identical output).
        self.run_colors: set[str] = set()
        self.underlines = False
        self.numbered = False

    # ------------------------------------------------------------------ inline text

    def link(self, target: str, display: str) -> str:
        if self.style.links.style == "underline":
            display = f"\\underline{{{display}}}"
        return f"\\href{{{target}}}{{{display}}}"

    def line_node(self, node_id: str, prefix: str, content: str, suffix: str) -> str:
        """One node's line, ending in its marker; records where the content sits (RenderedTex.spans)
        so the compile worker can mark it for the layout map (D-56)."""
        if content.strip():  # empty content starts no paragraph, so it must get no mark
            self.spans[node_id] = (len(prefix), len(prefix) + len(content))
        return f"{prefix}{content}{suffix}%@n:{node_id}"

    def runs(self, runs: list[Run]) -> str:
        """Each run, innermost first: underline, colour, link, italic, bold (DOCUMENT_MODEL.md →
        Content tree). The colour sits inside the link so it beats hyperref's `colorlinks`
        colour; a link the style already underlines isn't underlined twice."""
        out = []
        for run in runs:
            text = escape_latex(run.text)
            target = href_target(run.url) if run.url else None
            if run.underline and not (target and self.style.links.style == "underline"):
                text = f"\\uline{{{text}}}"
                self.underlines = True
            if run.color is not None:
                text = f"\\textcolor{{slc{run.color}}}{{{text}}}"
                self.run_colors.add(run.color)
            if target:
                text = self.link(target, text)
            if run.italic:
                text = f"\\textit{{{text}}}"
            if run.bold:
                text = f"\\textbf{{{text}}}"
            out.append(text)
        return "".join(out)

    def styled(self, node: Node, key: str, tex: str, *, linked: bool = False) -> str:
        """A text field as the user styled it (FieldStyle), innermost first: underline, colour,
        italic or upright, bold or medium. Unstyled fields come back unchanged; a linked field the
        link style already underlines isn't underlined twice."""
        st = node.field_styles.get(key)
        if st is None or not tex:
            return tex
        if st.underline and not (linked and self.style.links.style == "underline"):
            tex = f"\\uline{{{tex}}}"
            self.underlines = True
        if st.color is not None:
            tex = f"\\textcolor{{slc{st.color}}}{{{tex}}}"
            self.run_colors.add(st.color)
        if st.italic is not None:
            tex = f"\\{'textit' if st.italic else 'textup'}{{{tex}}}"
        if st.bold is not None:
            tex = f"\\{'textbf' if st.bold else 'textmd'}{{{tex}}}"
        return tex

    # ------------------------------------------------------------------ header

    def contact(self, node: Node) -> str:
        url = node.fields.get("url")
        kind = node.fields["type"]
        target = None
        if url:
            target = href_target(url)
        elif kind == "email":
            target = mailto_target(node.fields["text"])
        elif kind == "link":
            target = href_target(node.fields["text"])
        text = self.styled(node, "text", escape_latex(node.fields["text"]), linked=bool(target))
        return self.link(target, text) if target else text

    def header(self, node: Node) -> list[str]:
        spec = self.style.header
        env = "center" if spec.align == "center" else "flushleft"
        size = self.style.fonts.name_size_pt
        name = self.styled(node, "name", escape_latex(node.fields["name"]))
        family = "\\slnamefont " if self._own_family("name") else ""
        if spec.name_smallcaps:
            self.require_smallcaps("name", "bold" if spec.name_bold else "regular")
        shape = "\\scshape " if spec.name_smallcaps else ""
        sized = f"\\fontsize{{{_num(size)}bp}}{{{_num(size * NAME_LEADING)}bp}}\\selectfont "
        inner = f"{family}{sized}{shape}{name}"
        name_tex = f"\\textbf{{{inner}}}" if spec.name_bold else f"{{{inner}}}"
        # R4: a contact with no text prints nothing, not a separator or an empty link.
        shown = [
            c
            for c in node.children
            if not c.hidden and (c.kind == "raw" or c.fields.get("text", "").strip())
        ]
        contacts = [c for c in shown if c.kind == "contact"]
        lines = [f"%@begin:{node.id}", f"\\begin{{{env}}}"]
        lines.append(f"    {name_tex}" + (" \\\\ \\vspace{1pt}" if contacts else ""))
        if contacts:
            lines.append("    \\small")
        sep = _sep(spec.contact_separator)
        # A separator's leading space can't start a line (TeX drops it), so it is written at the
        # end of the previous contact's line, before the marker comment.
        trailing = " " if sep.startswith(" ") else ""
        lead_sep = sep.lstrip()
        breaks = self.line_breaks(len(contacts))
        index = 0
        for child in shown:  # tree order, raw children included
            if child.kind == "raw":
                lines += self.raw(child)
                continue
            lead = "" if index == 0 else ("\\\\ " if index in breaks else lead_sep)
            end = trailing if index + 1 < len(contacts) and (index + 1) not in breaks else ""
            lines.append(self.line_node(child.id, f"    {lead}", self.contact(child), end))
            index += 1
        lines += [f"\\end{{{env}}}", f"%@end:{node.id}"]
        return lines

    def require_smallcaps(self, role: str, series: str) -> None:
        """Refuse small caps the font can't produce: they would silently come out upright."""
        fonts = self.style.fonts
        ref = {"name": fonts.name, "heading": fonts.heading}[role]
        family = _family(ref.family)
        if not family.has_smallcaps(series):
            raise UnsupportedStyle(
                f"{family.name} has no {series} small caps for the {role}; "
                "turn small caps off or pick a font that has them"
            )

    # ------------------------------------------------------------------ sections

    def _section_type(self, section: Node) -> SectionType:
        return cast(SectionType, section.fields["type"])  # validated by the Node model

    def heading_text(self, title: str) -> str:
        case = self.style.heading.case
        if case == "upper":
            title = title.upper()
        elif case == "title":
            title = " ".join(w[:1].upper() + w[1:] for w in title.split(" "))
        return escape_latex(title)

    def section_title(self, node: Node) -> str:
        return self.styled(node, "title", self.heading_text(node.fields["title"]))

    def section(self, node: Node) -> list[str]:
        lines = [f"%@begin:{node.id}", f"\\section{{{self.section_title(node)}}}"]
        visible = [c for c in node.children if not c.hidden]
        i = 0
        while i < len(visible):
            kind = visible[i].kind
            j = i
            while j < len(visible) and visible[j].kind == kind:
                j += 1
            lines += self.group(node, kind, visible[i:j])
            i = j
        lines.append(f"%@end:{node.id}")
        return lines

    def group(self, section: Node, kind: str, nodes: list[Node]) -> list[str]:
        if kind == "entry":
            out = ["  \\resumeSubHeadingListStart"]
            for entry in nodes:
                out += self.entry(section, entry)
            return [*out, "  \\resumeSubHeadingListEnd"]
        if kind == "bullet":
            start, end = self.list_macros(section)
            out = [f"  {start}"]
            out += [
                self.line_node(b.id, "    \\resumeItem{", self.runs(b.runs), "} ") for b in nodes
            ]
            return [*out, f"  {end}"]
        if kind == "paragraph":
            out = [f"  \\begin{{itemize}}[{self.list_options}]"]
            out += [
                self.line_node(p.id, "    \\small{\\item{", self.runs(p.runs), "}} ") for p in nodes
            ]
            return [*out, "  \\end{itemize}"]
        if kind == "skills_row":
            out = [f" \\begin{{itemize}}[{self.list_options}]", "    \\small{\\item{"]
            for k, row in enumerate(nodes):
                end = "" if k == len(nodes) - 1 else " \\\\"
                out.append(self.line_node(row.id, "     ", self.skills_row(row), f"{end} "))
            return [*out, "    }}", " \\end{itemize}"]
        out = []
        for raw in nodes:
            out += self.raw(raw)
        return out

    def skills_row(self, row: Node) -> str:
        spec = self.style.skills
        items = _sep(spec.separator).join(escape_latex(i) for i in row.items)
        raw_label = row.fields.get("label", "").strip()
        if not raw_label:
            return f"{{{items}}}"  # no label: no stray bold group or leading colon
        label = self.styled(row, "label", escape_latex(raw_label))
        label = f"\\textbf{{{label}}}" if spec.label_bold else label
        return f"{label}{{{escape_latex(spec.label_suffix)} {items}}}"

    # ------------------------------------------------------------------ entries

    def line_breaks(self, count: int) -> set[int]:
        """The contact indices (0-based) that start a new header line."""
        return {ceil(count / 2)} if self.style.header.contact_lines == 2 else set()

    def layout(self, section_type: SectionType) -> str:
        return self.params.layouts.get(section_type, "subheading")

    def url_text(self, url: str) -> str:
        """Readable, escaped text for a link that has none of its own."""
        return href_display(url)

    def rows(self, section_type: SectionType) -> list[EntryRow]:
        return self.params.entry_rows.get(section_type, self.style.entry_rows)

    def slot(self, entry: Node, slot: Slot | None, *, project: bool) -> str:
        if slot is None:
            return ""
        parts = []
        for field in slot.fields:
            if field == "items":
                if entry.items:
                    tech = ", ".join(escape_latex(i) for i in entry.items)
                    parts.append(f"\\emph{{{tech}}}" if project else tech)
                continue
            value = entry.fields.get(field, "")
            if not value:
                continue
            linked = field == "title" and bool(href_target(entry.fields.get("url") or ""))
            text = self.styled(entry, field, escape_latex(value), linked=linked)
            if field == "title":
                if entry.fields.get("url") and (target := href_target(entry.fields["url"])):
                    text = self.link(target, text)
                if project:
                    text = f"\\textbf{{{text}}}"
            parts.append(text)
        return _sep(slot.separator).join(parts)

    def leftover(self, node: Node, rows: list[EntryRow]) -> str:
        """Entry text that no row shows, so it can be printed instead of silently dropped."""
        slotted = {f for r in rows for s in (r.left, r.right) if s for f in s.fields}
        parts = []
        for field in ("title", "org", "location", "dates", "subtitle"):
            value = node.fields.get(field, "").strip()
            if value and field not in slotted:
                parts.append(self.styled(node, field, escape_latex(value)))
        if node.items and "items" not in slotted:
            parts.append(", ".join(escape_latex(i) for i in node.items))
        url = node.fields.get("url")
        title_shown = "title" in slotted and node.fields.get("title", "").strip()
        if url and not title_shown and (target := href_target(url)):
            parts.append(self.link(target, self.url_text(url)))
        return ", ".join(parts)

    def entry(self, section: Node, node: Node) -> list[str]:
        section_type = self._section_type(section)
        layout = self.layout(section_type)
        rows = self.rows(section_type)
        lines = [f"%@begin:{node.id}"]
        if layout == "project" or len(rows) == 1:
            left = self.slot(node, rows[0].left, project=layout == "project")
            right = self.slot(node, rows[0].right, project=False)
            if layout != "project" and not self.plain_cells:
                left = f"\\textbf{{{left}}}" if left else ""
            lines.append(f"    \\resumeProjectHeading{{{left}}}{{{right}}}")
            used = rows[:1]
        else:
            lines += self.subheading(node, rows)
            used = rows[:3]
        if rest := self.leftover(node, used):  # never drop text the rows don't place (D-53)
            lines.append(f"    \\resumeSubSubheading{{{rest}}}{{}}")
        children = [c for c in node.children if not c.hidden]
        if any(c.kind == "bullet" for c in children):
            start, end = self.list_macros(node)
            lines.append(f"      {start}")
            for child in children:
                if child.kind == "bullet":
                    lines.append(
                        self.line_node(
                            child.id, "        \\resumeItem{", self.runs(child.runs), "} "
                        )
                    )
                else:
                    lines += self.raw(child)
            lines.append(f"      {end}")
        else:
            for child in children:
                lines += self.raw(child)
        lines.append(f"%@end:{node.id}")
        return lines

    def subheading(self, node: Node, rows: list[EntryRow]) -> list[str]:
        """An entry's heading rows: two in `\\resumeSubheading`, a third in
        `\\resumeSubSubheading`."""
        cells = [self.slot(node, s, project=False) for r in rows[:2] for s in (r.left, r.right)]
        lines = ["    \\resumeSubheading" + "".join(f"{{{c}}}" for c in cells)]
        if len(rows) == 3:
            extra = [self.slot(node, s, project=False) for s in (rows[2].left, rows[2].right)]
            lines.append("    \\resumeSubSubheading" + "".join(f"{{{c}}}" for c in extra))
        return lines

    def list_macros(self, owner: Node) -> tuple[str, str]:
        """The list a node's bullets go in: numbered when the user chose numbers for it."""
        if owner.fields.get("list") == LIST_NUMBER:
            self.numbered = True
            return "\\resumeNumListStart", "\\resumeNumListEnd"
        return "\\resumeItemListStart", "\\resumeItemListEnd"

    def extra_preamble(self) -> list[str]:
        """Preamble lines for what the body used; call after `body()`. Empty for a document with
        no run colours, underlines or numbered lists, so its output doesn't change."""
        lines = [
            f"\\definecolor{{slc{name}}}{{rgb}}{{{_rgb(PALETTE[name])}}}"
            for name in sorted(self.run_colors)
        ]
        if self.underlines:
            lines.append("\\usepackage[normalem]{ulem}")
        if self.numbered and self.defines_num_list:
            lines += [
                f"\\newcommand{{\\resumeNumListStart}}{{\\begin{{enumerate}}[{NUM_LIST_OPTIONS}]}}",
                "\\newcommand{\\resumeNumListEnd}{\\end{enumerate}\\vspace{-5pt}}",
            ]
        return lines

    def raw(self, node: Node) -> list[str]:
        # split("\n"), not splitlines(): TeX ends lines only at newlines, so must the line map.
        return [f"%@begin:{node.id}", *(node.latex or "").split("\n"), f"%@end:{node.id}"]

    # ------------------------------------------------------------------ document

    def _own_family(self, role: str) -> bool:
        fonts = self.style.fonts
        ref = fonts.name if role == "name" else fonts.heading
        return ref.family != fonts.body.family

    def body(self, tree: ContentTree) -> str:
        lines: list[str] = []
        for node in tree.root.children:
            if node.hidden:
                continue
            if node.kind == "header":
                lines += self.header(node)
            elif node.kind == "section":
                lines += ["", *self.section(node)]
            else:
                lines += self.raw(node)
        return "\n".join(lines)

    def font_lines(self) -> list[str]:
        fonts = self.style.fonts
        lines = [font_declaration(_family(fonts.body.family), extra=(NO_TEX_LIGATURES,))]
        for role, command in (
            ("name", "newfontfamily\\slnamefont"),
            ("heading", "newfontfamily\\slheadingfont"),
        ):
            if self._own_family(role):
                ref = fonts.name if role == "name" else fonts.heading
                lines.append(font_declaration(_family(ref.family), command, (NO_TEX_LIGATURES,)))
        return lines

    def heading_format(self) -> tuple[str, str]:
        spec = self.style.heading
        size = self.style.fonts.heading_size_pt
        parts = ["\\color{slheading}"]
        if self._own_family("heading"):
            parts.append("\\slheadingfont")
        rule = f"\\color{{slrule}}\\titlerule[{_num(spec.rule_weight_pt)}bp]"
        if spec.rule == "above":
            parts.append(f"{{{rule}}}\\vspace{{{RULE_ABOVE_GAP_PT}pt}}")  # block shape
        if spec.case == "smallcaps":
            self.require_smallcaps("heading", "bold" if spec.bold else "regular")
            parts.append("\\scshape")
        if spec.bold:
            parts.append("\\bfseries")
        parts.append(
            f"\\raggedright\\fontsize{{{_num(size)}bp}}{{{_num(size * HEADING_LEADING)}bp}}"
            "\\selectfont"
        )
        # Braced: the rule's own [weight] would otherwise end titlesec's [after] argument.
        after = f"{{{rule}}} " if spec.rule == "below" else ""
        return "".join(parts), after


def _rgb(value: str) -> str:
    """`#rrggbb` as the `color` package's rgb model: three 0-1 fractions."""
    h = value.lstrip("#")
    return ",".join(_num(int(h[i : i + 2], 16) / 255) for i in (0, 2, 4))


class JakesAdapter:
    id = "jakes"
    tier = "A"
    params_model = JakesParams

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

    def params(self, style: StyleSpec) -> JakesParams:
        return JakesParams.model_validate(style.adapter_params)

    def renderer(self, style: StyleSpec) -> _Renderer:
        """The body renderer the code-pane parser reads LaTeX back through."""
        return _Renderer(style, self.params(style))

    def render(self, tree: ContentTree, style: StyleSpec) -> RenderedTex:
        if style.adapter != self.id:
            raise UnsupportedStyle(f"style is for adapter {style.adapter!r}, not {self.id!r}")
        params = self.params(style)
        r = _Renderer(style, params)
        margins = style.page.margins_pt
        heading_format, heading_after = r.heading_format()
        body = r.body(tree)  # first: the preamble loads only what the body used
        tex = self._env.get_template(TEMPLATE).render(
            paper="a4paper" if style.page.size == "a4" else "letterpaper",
            class_size=_class_size(style.fonts.base_size_pt),
            font_lines=r.font_lines(),
            needs_amssymb=style.bullets.glyph == SMALL_SQUARE,
            colors={k: _rgb(v) for k, v in style.colors.model_dump().items()},
            margins={
                "left": _num(margins.left - FULLPAGE_MARGIN_BP),
                "width": _num(2 * FULLPAGE_MARGIN_BP - margins.left - margins.right),
                "top": _num(margins.top - FULLPAGE_MARGIN_BP),
                "height": _num(2 * FULLPAGE_MARGIN_BP - margins.top - margins.bottom),
            },
            line_spread=_num(style.spacing.line_spread),
            link_setup=(
                "\\hypersetup{colorlinks=true, urlcolor=sllink, linkcolor=sllink}"
                if style.links.style == "colored"
                else ""
            ),
            heading_format=heading_format,
            heading_shape="[block]" if style.heading.rule == "above" else "",
            heading_after=heading_after,
            width=_num(params.subheading_width),
            item_list_options=_BULLET_OPTIONS[style.bullets.glyph],
            raw_preamble=style.raw_preamble or "",
            extra_preamble=r.extra_preamble(),
            body=body,
        )
        return RenderedTex(tex=tex, line_map=line_map(tex), spans=r.spans)

    def parse(self, tex: str, base: DocumentVersion) -> "jakes_parse.ParseResult":
        """The code pane's edit read back against `base` (DOCUMENT_MODEL.md, Parsing contract).
        Raises `TexParseError` with a line and column."""
        return jakes_parse.parse(self, tex, base)

    def parse_tex(self, tex: str, base: DocumentVersion) -> tuple[ContentTree, StyleSpec]:
        """`parse` in the shape `docmodel.apply` takes for `replace_tex`."""
        result = self.parse(tex, base)
        return result.tree, result.style

    def fingerprint(self, model: PageModel) -> float:
        """0..1: how much the PDF looks like Jake's template (Tier A, REPLICA_ENGINE.md §2)."""
        return jakes_extract.fingerprint(model)

    def extract(self, model: PageModel) -> tuple[ContentTree, StyleSpec]:
        """The tree and style of a Jake's-template PDF. Raises `NotJakes`."""
        return jakes_extract.extract(model)

    def assets(self, style: StyleSpec) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for ref in (style.fonts.body, style.fonts.heading, style.fonts.name):
            out.update(_family(ref.family).assets())
        return out

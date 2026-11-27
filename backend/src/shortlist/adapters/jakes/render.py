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
from shortlist.adapters.escape import escape_latex, href_target, mailto_target
from shortlist.adapters.fontspec import font_declaration
from shortlist.adapters.jakes.params import JakesParams
from shortlist.docmodel.fonts import catalogue
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import ContentTree, EntryRow, Node, Run, Slot, StyleSpec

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
    def __init__(self, style: StyleSpec, params: JakesParams) -> None:
        self.style = style
        self.params = params

    # ------------------------------------------------------------------ inline text

    def link(self, target: str, display: str) -> str:
        if self.style.links.style == "underline":
            display = f"\\underline{{{display}}}"
        return f"\\href{{{target}}}{{{display}}}"

    def runs(self, runs: list[Run]) -> str:
        out = []
        for run in runs:
            text = escape_latex(run.text)
            if run.url and (target := href_target(run.url)):
                text = self.link(target, text)
            if run.italic:
                text = f"\\textit{{{text}}}"
            if run.bold:
                text = f"\\textbf{{{text}}}"
            out.append(text)
        return "".join(out)

    # ------------------------------------------------------------------ header

    def contact(self, node: Node) -> str:
        text = escape_latex(node.fields["text"])
        url = node.fields.get("url")
        kind = node.fields["type"]
        target = None
        if url:
            target = href_target(url)
        elif kind == "email":
            target = mailto_target(node.fields["text"])
        elif kind == "link":
            target = href_target(node.fields["text"])
        return self.link(target, text) if target else text

    def header(self, node: Node) -> list[str]:
        spec = self.style.header
        env = "center" if spec.align == "center" else "flushleft"
        size = self.style.fonts.name_size_pt
        name = escape_latex(node.fields["name"])
        family = "\\slnamefont " if self._own_family("name") else ""
        shape = "\\scshape " if spec.name_smallcaps else ""
        sized = f"\\fontsize{{{_num(size)}bp}}{{{_num(size * NAME_LEADING)}bp}}\\selectfont "
        inner = f"{family}{sized}{shape}{name}"
        name_tex = f"\\textbf{{{inner}}}" if spec.name_bold else f"{{{inner}}}"
        contacts = [c for c in node.children if c.kind == "contact" and not c.hidden]
        lines = [f"%@begin:{node.id}", f"\\begin{{{env}}}"]
        lines.append(f"    {name_tex}" + (" \\\\ \\vspace{1pt}" if contacts else ""))
        if contacts:
            lines.append("    \\small")
            sep = _sep(spec.contact_separator).strip()
            break_after = ceil(len(contacts) / 2) if spec.contact_lines == 2 else len(contacts)
            for i, contact in enumerate(contacts):
                lead = "" if i == 0 else ("\\\\ " if i == break_after else f"{sep} ")
                lines.append(f"    {lead}{self.contact(contact)} %@n:{contact.id}")
        for raw in (c for c in node.children if c.kind == "raw" and not c.hidden):
            lines += self.raw(raw)
        lines += [f"\\end{{{env}}}", f"%@end:{node.id}"]
        return lines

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

    def section(self, node: Node) -> list[str]:
        lines = [f"%@begin:{node.id}", f"\\section{{{self.heading_text(node.fields['title'])}}}"]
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
            out = ["  \\resumeItemListStart"]
            out += [f"    \\resumeItem{{{self.runs(b.runs)}}} %@n:{b.id}" for b in nodes]
            return [*out, "  \\resumeItemListEnd"]
        if kind == "paragraph":
            out = ["  \\begin{itemize}[leftmargin=0.15in, label={}]"]
            out += [f"    \\small{{\\item{{{self.runs(p.runs)}}}}} %@n:{p.id}" for p in nodes]
            return [*out, "  \\end{itemize}"]
        if kind == "skills_row":
            out = [" \\begin{itemize}[leftmargin=0.15in, label={}]", "    \\small{\\item{"]
            for k, row in enumerate(nodes):
                end = "" if k == len(nodes) - 1 else " \\\\"
                out.append(f"     {self.skills_row(row)}{end} %@n:{row.id}")
            return [*out, "    }}", " \\end{itemize}"]
        out = []
        for raw in nodes:
            out += self.raw(raw)
        return out

    def skills_row(self, row: Node) -> str:
        spec = self.style.skills
        label = escape_latex(row.fields.get("label", ""))
        label = f"\\textbf{{{label}}}" if spec.label_bold else label
        items = _sep(spec.separator).join(escape_latex(i) for i in row.items)
        return f"{label}{{{escape_latex(spec.label_suffix)} {items}}}"

    # ------------------------------------------------------------------ entries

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
            text = escape_latex(value)
            if field == "title":
                if entry.fields.get("url") and (target := href_target(entry.fields["url"])):
                    text = self.link(target, text)
                if project:
                    text = f"\\textbf{{{text}}}"
            parts.append(text)
        return f" {_sep(slot.separator).strip()} ".join(parts)

    def entry(self, section: Node, node: Node) -> list[str]:
        section_type = self._section_type(section)
        layout = self.params.layouts.get(section_type, "subheading")
        rows = self.rows(section_type)
        lines = [f"%@begin:{node.id}"]
        if layout == "project" or len(rows) == 1:
            left = self.slot(node, rows[0].left, project=layout == "project")
            right = self.slot(node, rows[0].right, project=False)
            if layout != "project":
                left = f"\\textbf{{{left}}}" if left else ""
            lines.append(f"    \\resumeProjectHeading{{{left}}}{{{right}}}")
        else:
            cells = [self.slot(node, s, project=False) for r in rows[:2] for s in (r.left, r.right)]
            lines.append("    \\resumeSubheading" + "".join(f"{{{c}}}" for c in cells))
            if len(rows) == 3:
                extra = [self.slot(node, s, project=False) for s in (rows[2].left, rows[2].right)]
                lines.append("    \\resumeSubSubheading" + "".join(f"{{{c}}}" for c in extra))
        children = [c for c in node.children if not c.hidden]
        if any(c.kind == "bullet" for c in children):
            lines.append("      \\resumeItemListStart")
            for child in children:
                if child.kind == "bullet":
                    lines.append(f"        \\resumeItem{{{self.runs(child.runs)}}} %@n:{child.id}")
                else:
                    lines += self.raw(child)
            lines.append("      \\resumeItemListEnd")
        else:
            for child in children:
                lines += self.raw(child)
        lines.append(f"%@end:{node.id}")
        return lines

    def raw(self, node: Node) -> list[str]:
        return [f"%@begin:{node.id}", *(node.latex or "").splitlines(), f"%@end:{node.id}"]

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
        cat = catalogue()
        lines = [font_declaration(cat.get(fonts.body.family), extra=(NO_TEX_LIGATURES,))]
        for role, command in (
            ("name", "newfontfamily\\slnamefont"),
            ("heading", "newfontfamily\\slheadingfont"),
        ):
            if self._own_family(role):
                ref = fonts.name if role == "name" else fonts.heading
                lines.append(font_declaration(cat.get(ref.family), command, (NO_TEX_LIGATURES,)))
        return lines

    def heading_format(self) -> tuple[str, str]:
        spec = self.style.heading
        size = self.style.fonts.heading_size_pt
        parts = ["\\color{slheading}"]
        if self._own_family("heading"):
            parts.append("\\slheadingfont")
        rule = f"\\color{{slrule}}\\titlerule[{_num(spec.rule_weight_pt)}bp]"
        if spec.rule == "above":
            parts.append(f"{{{rule}}}\\vspace{{2pt}}")  # block shape: rule, then title
        if spec.case == "smallcaps":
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

    def render(self, tree: ContentTree, style: StyleSpec) -> RenderedTex:
        if style.adapter != self.id:
            raise UnsupportedStyle(f"style is for adapter {style.adapter!r}, not {self.id!r}")
        r = _Renderer(style, self.params(style))
        margins = style.page.margins_pt
        heading_format, heading_after = r.heading_format()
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
            width=_num(r.params.subheading_width),
            item_list_options=_BULLET_OPTIONS[style.bullets.glyph],
            raw_preamble=style.raw_preamble or "",
            body=r.body(tree),
        )
        return RenderedTex(tex=tex, line_map=line_map(tex))

    def assets(self, style: StyleSpec) -> dict[str, Path]:
        cat = catalogue()
        out: dict[str, Path] = {}
        for ref in (style.fonts.body, style.fonts.heading, style.fonts.name):
            out.update(cat.get(ref.family).assets())
        return out

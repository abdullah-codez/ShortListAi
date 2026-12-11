"""Jake's adapter, code-pane parser (M1-T8, DOCUMENT_MODEL.md → Parsing contract, D-59).

`parse(tex, base)` reads LaTeX the adapter generated and the user may have edited, against the
document version it was generated from:

- A marked region the user didn't touch keeps its node exactly (hidden children included), so
  `render(parse(render(doc))) == render(doc)` holds by construction.
- An edited one-line node (bullet, paragraph, skills row, contact), entry, section heading or
  name is read back through the template's macro grammar and becomes `origin="user"`.
- A marked region that no longer matches the grammar becomes a `raw` node holding the user's
  LaTeX (comments dropped: raw LaTeX can't hold them, D-55), with the same id.
- Unmarked lines the user added inside a container become a new `raw` node there.
- Lines added to the preamble become `style.raw_preamble`. Changing or deleting a generated
  preamble line is refused: the template owns those lines, and the style panel changes them.
- Unbalanced braces, environments or markers, CRLF aside (normalised), reject the whole edit
  with a line and column; so does raw LaTeX the allow-list refuses (D-55).
"""

import difflib
import re
from dataclasses import dataclass, field
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, ValidationError

from shortlist.docmodel.ids import new_node_id
from shortlist.docmodel.kinds import SectionType
from shortlist.docmodel.models import (
    ContentTree,
    DocumentVersion,
    EntryRow,
    FieldStyle,
    Node,
    Slot,
    StyleSpec,
)
from shortlist.docmodel.palette import PALETTE

_MARKER = re.compile(r"%@(n|begin|end):([A-Za-z0-9_.\-]+)\s*$")
_BEGIN_DOC = "\\begin{document}"
_END_DOC = "\\end{document}"
_UNESCAPE = [
    ("\\textbackslash{}", "\\"), ("\\textasciitilde{}", "~"), ("\\textasciicircum{}", "^"),
    ("\\&", "&"), ("\\%", "%"), ("\\$", "$"), ("\\#", "#"), ("\\_", "_"), ("\\{", "{"),
    ("\\}", "}"),
]  # fmt: skip
_ENV = re.compile(r"\\(begin|end)\{([^{}]*)\}")


class TexParseError(ValueError):
    """The edit can't be applied; the document is unchanged (API.md: `latex_parse_error`)."""

    def __init__(self, message: str, line: int, col: int = 1) -> None:
        super().__init__(f"line {line}, col {col}: {message}")
        self.message = message
        self.line = line
        self.col = col


class ParseResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tree: ContentTree
    style: StyleSpec
    raw_nodes: list[str]  # ids of nodes that are raw because of this edit (API.md)


class _NoMatch(ValueError):
    """The text doesn't follow the template's grammar (the node becomes raw)."""


# ------------------------------------------------------------------ text checks


def _strip_comment(line: str) -> str:
    for i, ch in enumerate(line):
        if ch == "%":
            run = len(line[:i]) - len(line[:i].rstrip("\\"))
            if run % 2 == 0:
                return line[:i]
    return line


def check_balance(lines: list[str]) -> None:
    """Braces and environments balance (comments and escaped braces aside), or TexParseError."""
    depth: list[tuple[int, int]] = []
    envs: list[tuple[str, int, int]] = []
    for n, line in enumerate(lines, start=1):
        code = _strip_comment(line)
        i = 0
        while i < len(code):
            ch = code[i]
            if ch == "\\":
                m = _ENV.match(code, i)
                if m:
                    if m.group(1) == "begin":
                        envs.append((m.group(2), n, i + 1))
                    elif not envs or envs[-1][0] != m.group(2):
                        raise TexParseError(
                            f"\\end{{{m.group(2)}}} doesn't match an open environment", n, i + 1
                        )
                    else:
                        envs.pop()
                    i = m.end()
                    continue
                i += 2  # an escaped character or the first letter of a command
                continue
            if ch == "{":
                depth.append((n, i + 1))
            elif ch == "}":
                if not depth:
                    raise TexParseError("unmatched }", n, i + 1)
                depth.pop()
            i += 1
    if depth:
        at, col = depth[-1]
        raise TexParseError("unmatched {", at, col)
    if envs:
        name, at, col = envs[-1]
        raise TexParseError(f"\\begin{{{name}}} is never closed", at, col)


# ------------------------------------------------------------------ regions


@dataclass
class _Region:
    id: str
    kind: str  # "n" one-line, "block"
    start: int  # 1-based line of the marker (or the begin marker)
    lines: list[str] = field(default_factory=list)  # all lines, markers included
    items: list["_Region | tuple[int, str]"] = field(default_factory=list)  # blocks only


def _regions(lines: list[str], first: int) -> list["_Region | tuple[int, str]"]:
    """The marker structure: one-line nodes, begin/end blocks (nested), and unmarked lines."""
    root: list[_Region | tuple[int, str]] = []
    stack: list[_Region] = []
    seen: set[str] = set()
    for k, line in enumerate(lines):
        n = first + k
        target = stack[-1].items if stack else root
        for open_region in stack:
            open_region.lines.append(line)
        m = _MARKER.search(line)
        if not m:
            target.append((n, line))
            continue
        kind, node_id = m.groups()
        if kind in ("n", "begin") and node_id in seen:
            raise TexParseError(f"marker for {node_id} repeats", n, m.start() + 1)
        if kind == "n":
            seen.add(node_id)
            target.append(_Region(node_id, "n", n, [line]))
        elif kind == "begin":
            seen.add(node_id)
            region = _Region(node_id, "block", n, [line])
            target.append(region)
            stack.append(region)
        else:
            if not stack or stack[-1].id != node_id:
                raise TexParseError(f"%@end:{node_id} without its %@begin", n, m.start() + 1)
            stack.pop()
    if stack:
        raise TexParseError(f"%@begin:{stack[-1].id} is never closed", stack[-1].start)
    return root


# ------------------------------------------------------------------ inline grammar


def _group(s: str, i: int) -> tuple[str, int]:
    """The `{...}` group starting at s[i], and the index after it."""
    if i >= len(s) or s[i] != "{":
        raise _NoMatch("expected {")
    depth, j = 0, i
    while j < len(s):
        ch = s[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1 : j], j + 1
        j += 1
    raise _NoMatch("unclosed group")


def unescape(text: str) -> str:
    """Escaped LaTeX text back to plain text; anything else that's LaTeX is no match."""
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\":
            for tex, plain in _UNESCAPE:
                if text.startswith(tex, i):
                    out.append(plain)
                    i += len(tex)
                    break
            else:
                raise _NoMatch(f"unexpected command at {text[i : i + 12]!r}")
            continue
        if text[i] in "{}$^~%&#_":
            raise _NoMatch(f"unescaped {text[i]!r}")
        out.append(text[i])
        i += 1
    return "".join(out)


def _link(text: str) -> tuple[str, str] | None:
    """`\\href{target}{\\underline{display}}` (or without the underline): (target, display)."""
    if not text.startswith("\\href"):
        return None
    target, i = _group(text, len("\\href"))
    display, j = _group(text, i)
    if j != len(text):
        return None
    if display.startswith("\\underline"):
        inner, k = _group(display, len("\\underline"))
        if k == len(display):
            display = inner
    return target, display


def _checked_target(target: str) -> str:
    """A link target as a url, if the renderer would link it (http, https, mailto, tel)."""
    from shortlist.adapters.escape import href_target

    url = _target_url(target)
    if href_target(url) is None:
        raise _NoMatch("not a link the template allows")
    return url


def _has_hidden(node: Node) -> bool:
    return any(c.hidden or _has_hidden(c) for c in node.children)


def _target_url(target: str) -> str:
    for tex, plain in (("\\%", "%"), ("\\#", "#"), ("\\&", "&"), ("\\_", "_")):
        target = target.replace(tex, plain)
    return target


def parse_runs(tex: str) -> list[dict[str, Any]]:
    """Inline runs as the renderer writes them: text, `\\textbf{}`, `\\textit{}`, links."""
    runs: list[dict[str, Any]] = []
    i = 0
    plain: list[str] = []

    def flush() -> None:
        if plain:
            runs.append({"text": unescape("".join(plain))})
            plain.clear()

    while i < len(tex):
        if tex.startswith("\\textcolor{slc", i):
            flush()
            name, j = _group(tex, i + len("\\textcolor"))
            color = name.removeprefix("slc")
            if color not in PALETTE:
                raise _NoMatch(f"unknown colour {name!r}")
            inner, k = _group(tex, j)
            for run in parse_runs(inner):
                run["color"] = color
                runs.append(run)
            i = k
            continue
        for cmd, flag in (
            ("\\textbf", "bold"), ("\\textit", "italic"), ("\\uline", "underline"), ("\\href", None)
        ):  # fmt: skip
            if tex.startswith(cmd, i) and (cmd == "\\href" or tex.startswith(cmd + "{", i)):
                flush()
                if flag is None:
                    _, j = _group(tex, i + len(cmd))
                    _, k = _group(tex, j)
                    link = _link(tex[i:k])
                    if link is None:
                        raise _NoMatch("bad link")
                    target, display = link
                    url = _checked_target(target)
                    for run in parse_runs(display) or [{"text": ""}]:
                        runs.append({**run, "url": url})
                    i = k
                else:
                    inner, j = _group(tex, i + len(cmd))
                    for run in parse_runs(inner):
                        run[flag] = True
                        runs.append(run)
                    i = j
                break
        else:
            if tex[i] == "\\":
                for esc, _ in _UNESCAPE:
                    if tex.startswith(esc, i):
                        plain.append(esc)
                        i += len(esc)
                        break
                else:
                    raise _NoMatch(f"unexpected command at {tex[i : i + 12]!r}")
            else:
                plain.append(tex[i])
                i += 1
    flush()
    return [r for r in runs if r["text"]]


# ------------------------------------------------------------------ the parser


def _content(line: str) -> str:
    """The line without its marker comment and surrounding whitespace."""
    m = _MARKER.search(line)
    return (line[: m.start()] if m else line).strip()


def _raw_latex(lines: list[str], at: int) -> str:
    """User LaTeX for a raw node: marker and other comments dropped (D-55)."""
    kept = [_strip_comment(line).rstrip() for line in lines]
    while kept and not kept[0].strip():
        kept.pop(0)
    while kept and not kept[-1].strip():
        kept.pop()
    if not kept:
        return ""
    return "\n".join(kept)


@dataclass
class _Parser:
    adapter: Any  # JakesAdapter (imported lazily to avoid a cycle)
    base: DocumentVersion
    renderer: Any
    expected: dict[str, list[str]]  # node id -> its lines in the base render
    raw_ids: list[str] = field(default_factory=list)
    index: dict[str, Node] = field(default_factory=dict)
    parent: dict[str, str] = field(default_factory=dict)  # node id -> its parent's kind

    def raw(self, node_id: str | None, lines: list[str], at: int) -> dict[str, Any]:
        latex = _raw_latex(lines, at)
        node_id = node_id or new_node_id()
        try:
            Node.model_validate({"id": node_id, "kind": "raw", "latex": latex})
        except ValidationError as exc:
            message = exc.errors()[0]["msg"].removeprefix("Value error, ")
            raise TexParseError(message, at) from exc
        self.raw_ids.append(node_id)
        return {"id": node_id, "kind": "raw", "latex": latex, "origin": "user"}

    def children(
        self, items: list["_Region | tuple[int, str]"], skeleton: set[str], parent: Node | None,
        section: Node | None,
    ) -> list[dict[str, Any]]:  # fmt: skip
        out: list[dict[str, Any]] = []
        pending: list[tuple[int, str]] = []

        def flush() -> None:
            if pending:
                out.append(self.raw(None, [line for _, line in pending], pending[0][0]))
                pending.clear()

        for item in items:
            if isinstance(item, tuple):
                _, line = item
                if not line.strip() or line.strip() in skeleton:
                    flush()
                    continue
                pending.append(item)
                continue
            flush()
            out.append(self.node(item, section))
        flush()
        if parent is not None:
            out = _with_hidden(parent, out)
        return out

    def node(self, region: _Region, section: Node | None) -> dict[str, Any]:
        base = self.index.get(region.id)
        if base is None:  # a marker the user made up: their LaTeX, as raw
            inner = region.lines[1:-1] if region.kind == "block" else [_content(region.lines[0])]
            return self.raw(None, inner, region.start)
        if [line for line in region.lines] == self.expected.get(region.id):
            return base.model_dump(mode="json", exclude_none=True)
        inner = region.lines[1:-1] if region.kind == "block" else [_content(region.lines[0])]
        if base.kind == "raw":
            return {**self.raw(base.id, inner, region.start), "origin": "user"}
        try:
            data = self.parse_node(region, base, section)
        except _NoMatch as exc:
            if base.kind in ("paragraph", "skills_row") or (
                base.kind == "bullet" and self.parent.get(base.id, "") == "section"
            ):
                # these sit inside a list the template opens; raw LaTeX there breaks the compile
                raise TexParseError(
                    f"this {base.kind.replace('_', ' ')} no longer matches the template ({exc}); "
                    "change its text only",
                    region.start,
                ) from exc
            if _has_hidden(base):
                raise TexParseError(
                    "this part holds hidden items; unhide them before rewriting it", region.start
                ) from exc
            return self.raw(base.id, inner, region.start)
        # Only a node whose own fields the user changed becomes theirs: editing a bullet changes
        # its entry's region, but not the entry (provenance; DOCUMENT_MODEL.md → Change tracking).
        own = base.model_dump(mode="json", exclude_none=True, exclude={"children", "origin"})
        if {k: v for k, v in data.items() if k not in ("children", "origin")} == own:
            data["origin"] = base.origin
        return data

    def parse_node(self, region: _Region, base: Node, section: Node | None) -> dict[str, Any]:
        data = base.model_dump(mode="json", exclude_none=True)
        data["origin"] = "user"
        text = _content(region.lines[0])
        if base.kind == "bullet":
            data["runs"] = parse_runs(_unwrap(text, "\\resumeItem"))
        elif base.kind == "paragraph":
            inner = _unwrap(text, "\\small")
            data["runs"] = parse_runs(_unwrap(inner, "\\item"))
        elif base.kind == "skills_row":
            data.update(self.skills_row(text.removesuffix("\\\\").rstrip(), base))
        elif base.kind == "contact":
            data["fields"], style = self.contact(text, base)
            data["field_styles"] = _restyled(base, "text", style)
        elif base.kind == "entry":
            assert section is not None
            data.update(self.entry(region, base, section))
        elif base.kind == "section":
            data.update(self.section(region, base))
        elif base.kind == "header":
            data.update(self.header(region, base))
        else:
            raise _NoMatch(base.kind)
        return data

    # -- one-line kinds

    def skills_row(self, text: str, base: Node) -> dict[str, Any]:
        spec = self.base.style.skills
        sep = _sep(spec.separator)
        label = ""
        style: dict[str, Any] = {}
        if text.startswith("{"):
            i = 0
        else:
            if text.startswith("\\"):  # a wrapped label: \textbf{..}, \textcolor{slcX}{..}, ..
                m = _COLOR_OPEN.match(text) or re.match(r"\\[A-Za-z]+(?=\{)", text)
                if m is None:  # an escaped character (\$, \&, ..) starts a bare label
                    i = text.index("{") if "{" in text else len(text)
                else:
                    _, i = _group(text, m.end())
            else:
                i = text.index("{") if "{" in text else len(text)
            label_tex = text[:i]
            if spec.label_bold and _wraps(label_tex, "\\textbf"):
                label_tex = _unwrap(label_tex, "\\textbf")
            label_tex, style = _peel(label_tex)
            label = unescape(label_tex)
        body, j = _group(text, i)
        if j != len(text):
            raise _NoMatch("trailing text")
        if label:
            suffix = _escape(spec.label_suffix) + " "
            if not body.startswith(suffix):
                raise _NoMatch("label suffix")
            body = body[len(suffix) :]
        items = [unescape(t) for t in body.split(sep)] if body else []
        out: dict[str, Any] = {"items": items, "fields": {"label": label} if label else {}}
        out["field_styles"] = _restyled(base, "label", style)
        return out

    def contact(self, text: str, base: Node) -> tuple[dict[str, Any], dict[str, Any]]:
        lead = _sep(self.base.style.header.contact_separator).lstrip()
        for prefix in ("\\\\ ", lead):
            if prefix and text.startswith(prefix):
                text = text[len(prefix) :]
                break
        text = text.strip()
        fields = dict(base.fields)
        link = _link(text)
        if link:
            target, display = link
            display, style = _peel(display)
            style = self._link_underline(base, "text", style)
            fields["text"] = unescape(display)
            if target != self._auto_target(fields):
                fields["url"] = _checked_target(target)
        else:
            text, style = _peel(text)
            fields["text"] = unescape(text)
            fields.pop("url", None)
        return fields, style

    def _link_underline(self, base: Node, key: str, style: dict[str, Any]) -> dict[str, Any]:
        """A linked field under the underline link style shows no `\\uline` of its own (the link
        underlines it), so its own underline is whatever the base says."""
        if self.base.style.links.style != "underline":
            return style
        out = {k: v for k, v in style.items() if k != "underline"}
        if base.field_styles.get(key, FieldStyle()).underline:
            out["underline"] = True
        return out

    def _auto_target(self, fields: dict[str, str]) -> str | None:
        plain = {k: v for k, v in fields.items() if k != "url"}
        node = Node.model_validate({"id": "x", "kind": "contact", "fields": plain})
        rendered = self.renderer.contact(node)
        found = _link(rendered)
        return found[0] if found else None

    # -- blocks

    def skeleton(self, node_id: str) -> set[str]:
        return {line.strip() for line in self.expected.get(node_id, []) if not _MARKER.search(line)}

    def section(self, region: _Region, base: Node) -> dict[str, Any]:
        first = region.items[0] if region.items else None
        if not isinstance(first, tuple) or not first[1].strip().startswith("\\section{"):
            raise _NoMatch("no heading")
        heading = first[1].strip()
        title_tex, end = _group(heading, len("\\section"))
        if end != len(heading):
            raise _NoMatch("heading")
        fields = dict(base.fields)
        styles = _restyled(base, "", {})
        if title_tex != self.renderer.section_title(base):
            title_tex, style = _peel(title_tex)
            fields["title"] = unescape(title_tex)
            styles = _restyled(base, "title", style)
        skeleton = self.skeleton(base.id) - {heading}
        kids = self.children(region.items[1:], skeleton, base, base)
        return {"fields": fields, "children": kids, "field_styles": styles}

    def header(self, region: _Region, base: Node) -> dict[str, Any]:
        fields = dict(base.fields)
        styles = _restyled(base, "", {})
        expected = self.expected.get(base.id, [])
        name_line = next((line for line in expected if "\\selectfont" in line), "")
        names = [it for it in region.items if isinstance(it, tuple) and "\\selectfont" in it[1]]
        if len(names) != 1:
            raise _NoMatch("name line")
        user_name = names[0][1]
        if user_name != name_line:
            # everything up to the name itself: the name's own wrappers may change
            opening = re.search(r"\\selectfont (?:\\scshape )?", name_line)
            prefix = name_line[: opening.end()] if opening else name_line
            if not user_name.startswith(prefix):
                raise TexParseError(
                    "only the name itself can change here; set its look in the style panel",
                    names[0][0],
                )
            m = re.search(r"\\selectfont (?:\\scshape )?(.*)$", user_name)
            if not m:
                raise _NoMatch("name")
            name = m.group(1).removesuffix(" \\\\ \\vspace{1pt}").rstrip()
            if not name.endswith("}"):
                raise _NoMatch("name group")
            name_tex, style = _peel(name[:-1])
            fields["name"] = unescape(name_tex)
            styles = _restyled(base, "name", style)
        skeleton = self.skeleton(base.id) - {name_line.strip()}
        rest = [it for it in region.items if it is not names[0]]
        kids = self.children(rest, skeleton, base, None)
        return {"fields": fields, "children": kids, "field_styles": styles}

    def entry(self, region: _Region, base: Node, section: Node) -> dict[str, Any]:
        section_type = cast(SectionType, section.fields["type"])
        r = self.renderer
        rows: list[EntryRow] = r.rows(section_type)
        layout = r.layout(section_type)
        expected = self.expected.get(base.id, [])
        heading_lines = [line for line in expected[1:] if _is_heading_row(line)]
        fields = dict(base.fields)
        items = base.items
        styles = _restyled(base, "", {})
        user_heads = [it for it in region.items if isinstance(it, tuple) and _is_heading_row(it[1])]
        if [h[1] for h in user_heads] != heading_lines:
            if len(user_heads) != len(heading_lines):
                raise _NoMatch("entry rows")
            fields, items, styles = self.entry_rows(user_heads, base, rows, layout)
        skeleton = self.skeleton(base.id) - {line.strip() for line in heading_lines}
        rest = [it for it in region.items if not (isinstance(it, tuple) and it in user_heads)]
        kids = self.children(rest, skeleton, base, section)
        out: dict[str, Any] = {"fields": fields, "children": kids, "field_styles": styles}
        if items:
            out["items"] = items
        else:
            out.pop("items", None)
        return out

    def entry_rows(
        self, heads: list[tuple[int, str]], base: Node, rows: list[EntryRow], layout: str
    ) -> tuple[dict[str, str], list[str], dict[str, Any]]:
        fields = {k: v for k, v in base.fields.items()}
        items = list(base.items)
        styles = _restyled(base, "", {})
        one_row = layout == "project" or len(rows) == 1
        rest = self.renderer.leftover(base, rows[:1] if one_row else rows[:3])
        if (
            rest
            and len(heads) > 1
            and heads[-1][1].strip() == f"\\resumeSubSubheading{{{rest}}}{{}}"
        ):
            heads = heads[:-1]  # the unchanged line of text no row shows: its fields stay
        first = heads[0][1].strip()
        if first.startswith("\\resumeEntryHead"):  # the generic class's rows with no empty one
            cells = self.entry_head_cells(heads, rows)
        elif first.startswith("\\resumeProjectHeading"):
            left, i = _group(first, len("\\resumeProjectHeading"))
            right, j = _group(first, i)
            if j != len(first):
                raise _NoMatch("project row")
            cells = [(rows[0].left, left, layout == "project"), (rows[0].right, right, False)]
            if layout != "project" and left and not self.renderer.plain_cells:
                left = _unwrap(left, "\\textbf")
                cells[0] = (rows[0].left, left, False)
        else:
            args, i = [], len("\\resumeSubheading")
            for _ in range(4):
                cell, i = _group(first, i)
                args.append(cell)
            if i != len(first):
                raise _NoMatch("subheading")
            cells = [(rows[0].left, args[0], False), (rows[0].right, args[1], False),
                     (rows[1].left, args[2], False), (rows[1].right, args[3], False)]  # fmt: skip
            if len(rows) == 3 and len(heads) >= 2:
                extra = heads[1][1].strip()
                a, k = _group(extra, len("\\resumeSubSubheading"))
                b, k = _group(extra, k)
                cells += [(rows[2].left, a, False), (rows[2].right, b, False)]
        if first.startswith("\\resumeEntryHead"):
            limit = len(cells) // 2
        else:
            limit = 2 if len(rows) == 3 and not first.startswith("\\resumeProject") else 1
        if len(heads) > limit:
            raise _NoMatch("leftover row changed")  # can't tell which field it was
        for slot, tex, project in cells:
            if slot is None:
                if tex:
                    raise _NoMatch("text in an empty slot")
                continue
            values = self.slot(slot, tex, project)
            for name in slot.fields:
                if name == "items":
                    items = values.get("items", [])
                elif name in values:
                    fields[name] = values[name]
                else:
                    fields.pop(name, None)
                if name != "items":
                    styles.pop(name, None)
                    found = values.get("_styles", {}).get(name, {})
                    if values.get("_linked") == name:
                        found = self._link_underline(base, name, found)
                    if found:
                        styles[name] = _restyled(base, name, found)[name]
            if "url" in values:
                if values["url"] is None:
                    fields.pop("url", None)  # the user removed the title's link
                else:
                    fields["url"] = values["url"]
        return fields, items, styles

    def entry_head_cells(
        self, heads: list[tuple[int, str]], rows: list[EntryRow]
    ) -> list[tuple[Slot | None, str, bool]]:
        """Cells of `\\resumeEntryHead{a}{..}{..}` and the `\\resumeEntryRow`s after it: each names
        the row its cells belong to; rows it leaves out were empty."""
        cells: list[tuple[Slot | None, str, bool]] = []
        seen: set[int] = set()
        for k, (_, line) in enumerate(heads):
            head = line.strip()
            macro = "\\resumeEntryHead" if k == 0 else "\\resumeEntryRow"
            if not head.startswith(macro):
                break  # a leftover row: the caller's count check refuses it
            letter, i = _group(head, len(macro))
            left, i = _group(head, i)
            right, i = _group(head, i)
            index = ("a", "b", "c").index(letter) if letter in ("a", "b", "c") else -1
            if i != len(head) or not 0 <= index < min(len(rows), 3) or index in seen:
                raise _NoMatch("entry row")
            seen.add(index)
            cells += [(rows[index].left, left, False), (rows[index].right, right, False)]
        return cells

    def slot(self, slot: Any, tex: str, project: bool) -> dict[str, Any]:
        sep = _sep(slot.separator)
        names = list(slot.fields)
        # a value may hold the separator itself ("College Station, TX"): split only as often as
        # there are fields, and the last field keeps the rest
        parts = tex.split(sep, len(names) - 1) if tex else []
        if not parts:
            return {}
        # the renderer skips empty fields, so fewer parts fill the first fields; the rest are
        # empty (a project with no tech list)
        out: dict[str, Any] = {name: "" for name in names[len(parts) :] if name != "items"}
        if "items" in names[len(parts) :]:
            out["items"] = []
        for name, part in zip(names, parts, strict=False):
            if name == "items":
                inner = _unwrap(part, "\\emph") if project else part
                out["items"] = [unescape(t) for t in inner.split(", ")]
                continue
            if name == "title":
                if project:
                    part = _unwrap(part, "\\textbf")
                link = _link(part)
                out["url"] = _checked_target(link[0]) if link else None
                if link:
                    part = link[1]
                    out["_linked"] = name
            part, style = _peel(part)
            if style:
                out.setdefault("_styles", {})[name] = style
            out[name] = unescape(part)
        return out


_HEADING_ROWS = (
    "\\resumeSubheading", "\\resumeProjectHeading", "\\resumeSubSubheading",
    "\\resumeEntryHead", "\\resumeEntryRow",
)  # fmt: skip


def _is_heading_row(line: str) -> bool:
    return line.strip().startswith(_HEADING_ROWS)


def _wraps(text: str, command: str) -> bool:
    if not text.startswith(command + "{"):
        return False
    _, end = _group(text, len(command))
    return end == len(text)


_COLOR_OPEN = re.compile(r"\\textcolor\{slc([a-z]+)\}")


def _peel(tex: str) -> tuple[str, dict[str, Any]]:
    """A field's text and its FieldStyle, undoing `_Renderer.styled` (outermost first): bold or
    medium, italic or upright, colour, underline. Only wrappers around the whole text count."""
    style: dict[str, Any] = {}
    for key, on, off in (("bold", "\\textbf", "\\textmd"), ("italic", "\\textit", "\\textup")):
        for command, value in ((on, True), (off, False)):
            if _wraps(tex, command):
                style[key] = value
                tex = _unwrap(tex, command)
                break
    m = _COLOR_OPEN.match(tex)
    if m and m.group(1) in PALETTE:
        inner, end = _group(tex, m.end())
        if end == len(tex):
            style["color"] = m.group(1)
            tex = inner
    if _wraps(tex, "\\uline"):
        style["underline"] = True
        tex = _unwrap(tex, "\\uline")
    return tex, style


def _restyled(base: Node, key: str, style: dict[str, Any]) -> dict[str, Any]:
    """The node's field styles with `key` set to what the code says (none: cleared)."""

    def dump(st: FieldStyle) -> dict[str, Any]:
        return st.model_dump(mode="json", exclude_none=True)

    styles = {k: dump(v) for k, v in base.field_styles.items() if k != key}
    if style:
        styles[key] = dump(FieldStyle.model_validate(style))
    return styles


def _unwrap(text: str, command: str) -> str:
    if not text.startswith(command + "{"):
        raise _NoMatch(command)
    inner, end = _group(text, len(command))
    if end != len(text):
        raise _NoMatch(f"text after {command}")
    return inner


def _sep(separator: str) -> str:
    from shortlist.adapters.jakes.render import _sep as render_sep

    return str(render_sep(separator))


def _escape(text: str) -> str:
    from shortlist.adapters.escape import escape_latex

    return escape_latex(text)


def _with_hidden(parent: Node, kids: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hidden children aren't in the LaTeX; they go back after the sibling they followed."""
    out = list(kids)
    ids = [k["id"] for k in out]
    previous: str | None = None
    for child in parent.children:
        if child.hidden:
            at = (
                ids.index(previous) + 1
                if previous in ids
                else (0 if previous is None else len(out))
            )
            out.insert(at, child.model_dump(mode="json", exclude_none=True))
            ids.insert(at, child.id)
        previous = child.id
    return out


def _index(node: Node, into: dict[str, Node], parents: dict[str, str]) -> None:
    into[node.id] = node
    for child in node.children:
        parents[child.id] = node.kind
        _index(child, into, parents)


def parse(adapter: Any, tex: str, base: DocumentVersion) -> ParseResult:
    """The edited document, or TexParseError. See the module docstring."""
    tex = tex.replace("\r\n", "\n").replace("\r", "\n")
    rendered = adapter.render(base.tree, base.style)
    if tex == rendered.tex:
        return ParseResult(tree=base.tree, style=base.style, raw_nodes=[])
    lines = tex.split("\n")
    check_balance(lines)
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith(_BEGIN_DOC))
        end = max(i for i, line in enumerate(lines) if line.startswith(_END_DOC))
    except (StopIteration, ValueError) as exc:
        raise TexParseError("the document needs \\begin{document} and \\end{document}", 1) from exc
    style = _preamble(adapter, lines[:start], base)
    base_lines = rendered.tex.split("\n")
    expected = {
        node_id: base_lines[first - 1 : last]
        for node_id, (first, last) in rendered.line_map.items()
    }
    parser = _Parser(adapter, base, adapter.renderer(base.style), expected)
    _index(base.tree.root, parser.index, parser.parent)
    body = lines[start + 1 : end]
    items = _regions(body, start + 2)
    kids = parser.children(items, _top_lines(base_lines), base.tree.root, None)
    try:
        tree = ContentTree.model_validate(
            {"root": {**base.tree.root.model_dump(mode="json", exclude_none=True),
                      "children": kids}}
        )  # fmt: skip
    except ValidationError as exc:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise TexParseError(f"the edited document isn't valid: {message}", start + 1) from exc
    return ParseResult(tree=tree, style=style, raw_nodes=parser.raw_ids)


def _doc_range(lines: list[str]) -> slice:
    start = next(i for i, line in enumerate(lines) if line.startswith(_BEGIN_DOC))
    end = max(i for i, line in enumerate(lines) if line.startswith(_END_DOC))
    return slice(start + 1, end)


def _top_lines(base_lines: list[str]) -> set[str]:
    """Unmarked lines the template puts at the top level of the body."""
    out = set()
    depth = 0
    for line in base_lines[_doc_range(base_lines)]:
        m = _MARKER.search(line)
        if m and m.group(1) == "begin":
            depth += 1
        elif m and m.group(1) == "end":
            depth -= 1
        elif depth == 0 and not m:
            out.add(line.strip())
    return out


def _preamble(adapter: Any, user: list[str], base: DocumentVersion) -> StyleSpec:
    """Lines added to the generated preamble become `raw_preamble`."""
    plain_style = base.style.model_copy(update={"raw_preamble": None})
    generated = adapter.render(base.tree, plain_style).tex.split("\n")
    generated = generated[
        : next(i for i, line in enumerate(generated) if line.startswith(_BEGIN_DOC))
    ]
    added: list[str] = []
    first_added = 0
    for op, g0, g1, u0, u1 in difflib.SequenceMatcher(
        a=generated, b=user, autojunk=False
    ).get_opcodes():
        if op == "equal":
            continue
        if op in ("replace", "delete") and any(line.strip() for line in generated[g0:g1]):
            line = u0 + 1
            raise TexParseError(
                "the generated preamble can't be edited here (use the style panel); "
                "add your own lines instead", line,
            )  # fmt: skip
        first_added = first_added or u0 + 1
        added += [_strip_comment(line).rstrip() for line in user[u0:u1]]
    raw = "\n".join(line for line in added if line.strip()) or None
    if raw == base.style.raw_preamble:
        return base.style
    try:
        return StyleSpec.model_validate({**base.style.model_dump(mode="json"), "raw_preamble": raw})
    except ValidationError as exc:
        message = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise TexParseError(message, first_added or 1) from exc

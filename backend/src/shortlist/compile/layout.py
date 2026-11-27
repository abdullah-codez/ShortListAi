"""The layout map: node id -> boxes on PDF pages (docs/STUDIO.md → Preview and layout map, D-56).

SyncTeX turned out unreliable for one-line nodes (the records for a bullet's line sit one or two
lines above it), so positions come from `zref-savepos` marks instead:

1. `instrument` copies the document and adds marks without changing a single line break:
   `\\usepackage{shortlist-marks}` goes on the `\\begin{document}` line, one-line nodes get
   `\\slstart{id}`/`\\slstop{id}` around their content (columns from the adapter's
   `RenderedTex.spans`), and `%@begin:`/`%@end:` lines get `\\slbegin{id}`/`\\slend{id}`.
   `shortlist-marks.sty` makes sure no mark adds a node to a vertical list, so the instrumented
   document typesets exactly like the original (a test compares the pages).
2. Tectonic writes the positions to `main.aux`.
3. `build_layout` turns them into boxes in PDF points, origin top-left, rounded to 0.1 pt.

A one-line node's box spans its content: from the start mark to the end mark on one line, or to
the full measure when it wraps. A block (entry, section, header, raw) runs from the top of its
first paragraph to the top of the paragraph after it, across the text width. Boxes split at
page breaks. A node with no marks in the output (hidden, or a block without paragraphs) has no
boxes.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

MARKS_STY = Path(__file__).with_name("shortlist-marks.sty")
MARKS_ASSET = "shortlist-marks.sty"
PT_TO_BP = 72 / 72.27
SP_TO_BP = PT_TO_BP / 65536
# A line's box above and below its baseline, as a share of the font size (Latin Modern's
# ascender and descender, rounded out so the box covers capitals and descenders).
ASCENT, DESCENT = 0.78, 0.26
# A block's box on a following page shorter than this is just the gap before the next block.
SLIVER = 3.0

_MARKER = re.compile(r"%@(n|begin|end):([A-Za-z0-9_.\-]+)\s*$")
_LABEL = re.compile(r"^\\zref@newlabel\{sl:([^{}]+)\}\{(.*)\}\s*$", re.M)
GEOMETRY = "@geometry"
_PROP = re.compile(r"\\(\w+)\{([^{}]*)\}")
_BEGIN_DOCUMENT = "\\begin{document}"


class Box(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    p: int  # 0-based page
    x0: float
    y0: float
    x1: float
    y1: float


class PageSize(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    w: float
    h: float


class LayoutMap(BaseModel):
    """What every compile returns to the studio (STUDIO.md)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int
    pages: list[PageSize]
    nodes: dict[str, list[Box]]


class LayoutError(ValueError):
    """The spans don't fit the document, or the compile wrote no usable marks."""


def instrument(tex: str, spans: dict[str, tuple[int, int]]) -> str:
    """A copy of `tex` with layout marks. Line count and line order are unchanged."""
    lines = tex.split("\n")
    begin_doc = next((i for i, line in enumerate(lines) if line.startswith(_BEGIN_DOCUMENT)), None)
    if begin_doc is None:
        raise LayoutError("no \\begin{document} line")
    lines[begin_doc] = "\\usepackage{shortlist-marks}" + lines[begin_doc]
    placed: set[str] = set()
    for i, line in enumerate(lines):
        m = _MARKER.search(line)
        if not m:
            continue
        kind, node_id = m.groups()
        if kind == "n":
            if node_id not in spans:
                continue  # a node the adapter didn't report gets no box
            start, end = spans[node_id]
            if not 0 <= start <= end <= m.start():
                raise LayoutError(f"span for {node_id} is outside its line")
            lines[i] = (
                f"{line[:start]}\\slstart{{{node_id}}}{line[start:end]}"
                f"\\slstop{{{node_id}}}{line[end:]}"
            )
            placed.add(node_id)
        else:
            cut = m.start()
            lines[i] = f"{line[:cut]}\\sl{kind}{{{node_id}}}{line[cut:]}"
    if missing := set(spans) - placed:
        raise LayoutError(f"spans for nodes without a marker: {sorted(missing)[:5]}")
    return "\n".join(lines)


@dataclass(frozen=True)
class _Mark:
    page: int  # 0-based
    x: float  # bp from the left
    y: float  # bp from the top
    size: float  # font size, bp (0 for a close mark)
    measure: float  # \linewidth, bp
    close: bool  # written at the end of the document, not at a paragraph


@dataclass(frozen=True)
class _Geometry:
    left: float
    top: float
    width: float
    height: float

    @property
    def bottom(self) -> float:
        return self.top + self.height


def _pt(value: str) -> float:
    return float(value.removesuffix("pt")) * PT_TO_BP


def _parse(aux: str, heights: list[float]) -> tuple[_Geometry, dict[tuple[str, str], _Mark]]:
    geometry: _Geometry | None = None
    marks: dict[tuple[str, str], _Mark] = {}
    for m in _LABEL.finditer(aux):
        name, body = m.groups()
        props = dict(_PROP.findall(body))
        if name == GEOMETRY:
            geometry = _Geometry(
                _pt(props["slleft"]), _pt(props["sltop"]),
                _pt(props["slwidth"]), _pt(props["slheight"]),
            )  # fmt: skip
            continue
        node, _, kind = name.rpartition(":")
        if "posx" in props:
            page = int(props["abspage"]) - 1
            if not 0 <= page < len(heights):
                continue
            marks[(node, kind)] = _Mark(
                page=page,
                x=int(props["posx"]) * SP_TO_BP,
                y=heights[page] - int(props["posy"]) * SP_TO_BP,
                size=float(props["slsz"] or 0) * PT_TO_BP,
                measure=_pt(props["sllw"]),
                close=False,
            )
        elif "slpage" in props:
            marks[(node, kind)] = _Mark(
                page=min(int(props["slpage"]) - 1, len(heights) - 1),
                x=0.0, y=_pt(props["sltotal"]), size=0.0, measure=0.0, close=True,
            )  # fmt: skip
    if geometry is None:
        raise LayoutError("the compile wrote no layout geometry")
    return geometry, marks


def _span_pages(
    g: _Geometry, first: tuple[int, float], last: tuple[int, float], x0: float, x1: float
) -> list[Box]:
    """Boxes from (page, y) `first` down to `last`, split at page breaks."""
    (p0, y0), (p1, y1) = first, last
    if p1 < p0:
        return []
    out = []
    for page in range(p0, p1 + 1):
        top = y0 if page == p0 else g.top
        bottom = y1 if page == p1 else g.bottom
        if page > p0 and bottom - top < SLIVER:
            continue  # only the gap before the next block, not content
        out.append(_box(page, x0, top, x1, max(bottom, top)))
    return out


def _box(page: int, x0: float, y0: float, x1: float, y1: float) -> Box:
    return Box(p=page, x0=round(x0, 1), y0=round(y0, 1), x1=round(x1, 1), y1=round(y1, 1))


def build_layout(aux: str, pages: list[PageSize], version: int) -> LayoutMap:
    """The layout map from the marks Tectonic wrote to `main.aux`."""
    g, marks = _parse(aux, [p.h for p in pages])
    nodes: dict[str, list[Box]] = {}
    blocks: set[str] = set()
    for (node, kind), start in sorted(marks.items()):
        if kind == "s" and (stop := marks.get((node, "x"))) is not None:
            asc, desc = ASCENT * start.size, DESCENT * start.size
            same_line = start.page == stop.page and abs(stop.y - start.y) < 0.5 * start.size
            if same_line:
                nodes[node] = [_box(start.page, start.x, start.y - asc, stop.x, start.y + desc)]
            else:
                right = max(start.x + start.measure, stop.x)
                first, last = (start.page, start.y - asc), (stop.page, stop.y + desc)
                nodes[node] = _span_pages(g, first, last, start.x, right)
        elif kind == "b" and (end := marks.get((node, "e"))) is not None and not start.close:
            first = (start.page, start.y - ASCENT * start.size)
            last = (end.page, g.top + end.y if end.close else end.y - ASCENT * end.size)
            if boxes := _span_pages(g, first, last, g.left, g.left + g.width):
                blocks.add(node)
                nodes[node] = boxes
    lines = [b for n, boxes in nodes.items() if n not in blocks for b in boxes]
    for node in blocks:
        nodes[node] = [_cover(box, lines) for box in nodes[node]]
    return LayoutMap(version=version, pages=pages, nodes=dict(sorted(nodes.items())))


def _cover(block: Box, lines: list[Box]) -> Box:
    """`block` grown to hold every line that starts inside it: negative skips can push the last
    line on a page a few points below the text area."""
    y1 = max([block.y1, *(b.y1 for b in lines if b.p == block.p and block.y0 <= b.y0 < block.y1)])
    return block if y1 == block.y1 else block.model_copy(update={"y1": y1})

"""Layout map through Tectonic (M1-T5, D-56) over 20 synthetic documents.

ROADMAP done-when: every node in 20 synthetic docs has boxes within 2 pt of the PDF text bbox.
Also: the marks change no pixel and no text (exact equality, not a similarity score), no box
edge cuts a glyph, blocks hold everything printed inside them, and children sit in parents.
"""

import copy
from typing import Any

import numpy as np
import pypdfium2 as pdfium
import pytest

from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.layout import MARKS_ASSET, MARKS_STY, build_layout, instrument
from shortlist.compile.pages import glyph_boxes, page_sizes, page_text, render_pages
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.store.payloads import Box, LayoutMap, PageSize
from tests import jakes_sample

pytestmark = pytest.mark.integration
ADAPTER = JakesAdapter()
TOLERANCE = 2.0  # pt, ROADMAP M1-T5
LONG = (
    "Developed a REST API using FastAPI and PostgreSQL to store data from learning management "
    "systems, cutting the time staff spend on reports by forty percent across three campuses"
)
FONTS = ["latin-modern-roman", "xcharter", "carlito", "caladea", "lato", "liberation-sans",
         "liberation-serif", "source-sans-3"]  # fmt: skip
SMALLCAPS = {"latin-modern-roman", "xcharter", "source-sans-3"}  # regular small caps (D-53)
Glyph = tuple[float, float, float, float]


def _reid(node: dict[str, Any], suffix: str) -> None:
    node["id"] += suffix
    for child in node.get("children", []):
        _reid(child, suffix)


def document(n: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Synthetic document `n` of 20: fonts, sizes, paper, heading styles and tree shapes vary."""
    data, style = jakes_sample.tree_data(), copy.deepcopy(jakes_sample.style_data())
    root = data["root"]["children"]
    font = FONTS[n % len(FONTS)]
    ref = {"family": font, "match": "chosen"}
    style["fonts"] = {**style["fonts"], "body": ref, "heading": ref, "name": ref,
                      "base_size_pt": [10, 10.95, 12][n % 3]}  # fmt: skip
    case = "smallcaps" if font in SMALLCAPS and n % 2 == 0 else ["upper", "as_is"][n % 2]
    style["heading"] = {**style["heading"], "case": case, "bold": False,
                        "rule": "above" if n % 4 == 1 else "below"}  # fmt: skip
    style["header"] = {**style["header"], "name_smallcaps": False}
    if n % 5 == 2:
        margins = {"top": 50, "bottom": 50, "left": 48, "right": 48}
        style["page"] = {"size": "a4", "margins_pt": margins}
    if n % 3 == 1:
        style["header"] = {**style["header"], "contact_lines": 2, "align": "left"}
    experience = root[2]["children"]
    if n % 2 == 1:
        experience[0]["children"][0]["runs"] = [{"text": LONG}]  # a wrapped bullet
    if n in (3, 9, 15):
        experience[1]["children"].append({"id": "s2.e2.empty", "kind": "bullet", "runs": []})
    if n in (4, 10, 16):  # raw nodes: inline in the header, in a bullet list, in a section
        root[0]["children"].insert(1, {"id": "h.raw", "kind": "raw", "latex": r"\textbullet{}"})
        experience[0]["children"].append(
            {"id": "s2.e1.raw", "kind": "raw", "latex": r"\item\small{Hand-written note}"}
        )
        root[3]["children"].append({"id": "s3.raw", "kind": "raw", "latex": r"\vspace{2pt}"})
    if n >= 12:  # long enough for a second page
        for k in range(3):
            entry = copy.deepcopy(experience[k])
            _reid(entry, f"x{k}")
            experience.append(entry)
    return data, style


def _loose_glyphs(pdf: bytes) -> list[list[Glyph]]:
    """Glyph boxes from the font's ascent and descent: the PDF's own text bbox."""
    doc = pdfium.PdfDocument(pdf)
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            text = page.get_textpage()
            h = page.get_height()
            boxes = []
            for c in range(text.count_chars()):
                left, bottom, right, top = text.get_charbox(c, loose=True)
                if right > left and not text.get_text_range(c, 1).isspace():
                    boxes.append((left, h - top, right, h - bottom))
            text.close()
            page.close()
            out.append(boxes)
        return out
    finally:
        doc.close()


def _ink(pdf: bytes) -> list[list[Glyph]]:
    doc = pdfium.PdfDocument(pdf)
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            text = page.get_textpage()
            h = page.get_height()
            boxes = []
            for c in range(text.count_chars()):
                left, bottom, right, top = text.get_charbox(c)
                if right > left and top > bottom:
                    boxes.append((left, h - top, right, h - bottom))
            text.close()
            page.close()
            out.append(boxes)
        return out
    finally:
        doc.close()


@pytest.fixture(scope="module", params=range(20))
def compiled(request: pytest.FixtureRequest, tectonic_bin: str) -> dict[str, Any]:
    data, style_data = document(request.param)
    style = StyleSpec.model_validate(style_data)
    r = ADAPTER.render(ContentTree.model_validate(data), style)
    assets = ADAPTER.assets(style)
    plain = compile_tex(r.tex, tectonic=tectonic_bin, timeout_s=300, assets=assets)
    marked = compile_tex(
        instrument(r.tex, r.spans), tectonic=tectonic_bin, timeout_s=300,
        assets={**assets, MARKS_ASSET: MARKS_STY},
    )  # fmt: skip
    pages = [PageSize(w=w, h=h) for w, h in page_sizes(marked.pdf)]
    return {
        "n": request.param, "data": data, "rendered": r, "plain": plain.pdf, "pdf": marked.pdf,
        "layout": build_layout(marked.aux, pages, 1, glyph_boxes(marked.pdf)),
        "loose": _loose_glyphs(marked.pdf),
    }  # fmt: skip


def _raw_ids(data: dict[str, Any]) -> set[str]:
    out: set[str] = set()

    def walk(node: dict[str, Any]) -> None:
        if node.get("kind") == "raw":
            out.add(node["id"])
        for child in node.get("children", []):
            walk(child)

    walk(data["root"])
    return out


def _inside(glyph: Glyph, box: Box) -> bool:
    cx, cy = (glyph[0] + glyph[2]) / 2, (glyph[1] + glyph[3]) / 2
    return box.x0 <= cx <= box.x1 and box.y0 <= cy <= box.y1


def test_the_marks_change_no_pixel_and_no_text(compiled: dict[str, Any]) -> None:
    ours, plain = render_pages(compiled["pdf"]), render_pages(compiled["plain"])
    assert len(ours) == len(plain)
    for a, b in zip(ours, plain, strict=True):
        assert np.array_equal(a, b), compiled["n"]
    assert page_text(compiled["pdf"]) == page_text(compiled["plain"])


def test_every_rendered_node_has_boxes(compiled: dict[str, Any]) -> None:
    layout: LayoutMap = compiled["layout"]
    r = compiled["rendered"]
    one_line = {n for n, (a, b) in r.line_map.items() if a == b}
    # every node with content: one-line nodes with a span (an empty bullet has none) and blocks
    # other than raw ones (a raw node may print nothing of its own)
    expected = set(r.spans) | (set(r.line_map) - one_line - _raw_ids(compiled["data"]))
    assert expected <= set(layout.nodes), (compiled["n"], expected - set(layout.nodes))
    if compiled["n"] >= 12:
        assert {b.p for boxes in layout.nodes.values() for b in boxes} == {0, 1}


def test_one_line_boxes_are_within_2pt_of_their_text(compiled: dict[str, Any]) -> None:
    layout: LayoutMap = compiled["layout"]
    for node in compiled["rendered"].spans:
        for box in layout.nodes.get(node, []):
            glyphs = [g for g in compiled["loose"][box.p] if _inside(g, box)]
            assert glyphs, (compiled["n"], node, box)
            x0, y0 = min(g[0] for g in glyphs), min(g[1] for g in glyphs)
            x1, y1 = max(g[2] for g in glyphs), max(g[3] for g in glyphs)
            where = (compiled["n"], node, box, (x0, y0, x1, y1))
            assert abs(box.y0 - y0) <= TOLERANCE, where
            assert abs(box.y1 - y1) <= TOLERANCE, where
            assert abs(box.x0 - x0) <= TOLERANCE, where
            tallest = max(g[3] - g[1] for g in glyphs)
            if y1 - y0 <= 1.5 * tallest:  # one line: the box ends where its text ends
                assert abs(box.x1 - x1) <= TOLERANCE, where


def test_no_box_edge_cuts_a_glyph(compiled: dict[str, Any]) -> None:
    ink = _ink(compiled["pdf"])
    for node in compiled["rendered"].spans:
        for box in compiled["layout"].nodes.get(node, []):
            for g in ink[box.p]:
                if _inside(g, box):
                    assert box.x0 - 0.5 <= g[0], (compiled["n"], node, box, g)
                    assert g[2] <= box.x1 + 0.5, (compiled["n"], node, box, g)


def test_blocks_hold_everything_printed_inside_them(compiled: dict[str, Any]) -> None:
    layout: LayoutMap = compiled["layout"]
    blocks = set(compiled["rendered"].line_map) - set(compiled["rendered"].spans)
    tight = _ink(compiled["pdf"])
    for node in blocks & set(layout.nodes):
        for box in layout.nodes[node]:
            for g in tight[box.p]:
                if _inside(g, box):
                    assert box.y0 - 0.2 <= g[1], (compiled["n"], node, box, g)
                    assert g[3] <= box.y1 + 0.2, (compiled["n"], node, box, g)
    (header,) = layout.nodes["header"]
    first_line = min(g[1] for g in tight[0])
    assert header.y0 <= first_line + 0.2  # the top of the name is inside the header


def _within(child: Box, parents: list[Box]) -> bool:
    return any(
        p.p == child.p and p.y0 - 1 <= child.y0 and child.y1 <= p.y1 + 1
        and p.x0 - 1 <= child.x0 and child.x1 <= p.x1 + 1
        for p in parents
    )  # fmt: skip


def test_children_sit_inside_their_parents(compiled: dict[str, Any]) -> None:
    nodes: dict[str, list[Box]] = compiled["layout"].nodes
    for section in compiled["data"]["root"]["children"][1:]:
        for entry in section.get("children", []):
            for box in nodes.get(entry["id"], []):
                assert _within(box, nodes[section["id"]]), (compiled["n"], entry["id"], box)
            for child in entry.get("children", []):
                for box in nodes.get(child["id"], []):
                    assert _within(box, nodes[entry["id"]]), (compiled["n"], child["id"], box)


def _text_in(pdf: bytes, b: Box) -> str:
    doc = pdfium.PdfDocument(pdf)
    try:
        page = doc[b.p]
        h = page.get_height()
        text = page.get_textpage()
        out = text.get_text_bounded(left=b.x0, bottom=h - b.y1, right=b.x1, top=h - b.y0)
        text.close()
        page.close()
        hyphens = {0x2010: "-", 0x2011: "-"}  # fonts map their hyphen glyph to these
        return " ".join(out.translate(hyphens).split())
    finally:
        doc.close()


def test_bullet_boxes_hold_their_own_text(compiled: dict[str, Any]) -> None:
    """Not circular with the 2 pt check: a box on the wrong line would hold the wrong words."""
    layout: LayoutMap = compiled["layout"]
    for section in compiled["data"]["root"]["children"][1:]:
        for entry in section.get("children", []):
            for bullet in entry.get("children", []):
                if bullet.get("kind") != "bullet" or bullet["id"] not in layout.nodes:
                    continue
                words = "".join(r["text"] for r in bullet["runs"]).split()
                text = " ".join(_text_in(compiled["pdf"], b) for b in layout.nodes[bullet["id"]])
                assert " ".join(words[:3]) in text, (compiled["n"], bullet["id"], text)

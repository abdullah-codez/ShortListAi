"""Layout map through Tectonic (M1-T5, D-56): the marks never move anything, every visible node
gets boxes, boxes hold their own text without cutting glyphs, and children sit inside parents."""

import copy
from typing import Any

import pypdfium2 as pdfium
import pytest

from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.layout import (
    MARKS_ASSET,
    MARKS_STY,
    Box,
    LayoutMap,
    PageSize,
    build_layout,
    instrument,
)
from shortlist.compile.pages import page_sizes, page_text, render_pages
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, StyleSpec
from tests import jakes_sample
from tests.visual import ssim

pytestmark = pytest.mark.integration
ADAPTER = JakesAdapter()
LONG = (
    "Developed a REST API using FastAPI and PostgreSQL to store data from learning management "
    "systems, cutting the time staff spend on reports by forty percent across three campuses"
)


def _two_pages() -> tuple[dict[str, Any], dict[str, Any]]:
    data = jakes_sample.tree_data()
    experience = data["root"]["children"][2]
    for k in range(3):
        entry = copy.deepcopy(experience["children"][k])

        def reid(node: dict[str, Any], suffix: str) -> None:
            node["id"] += suffix
            for child in node.get("children", []):
                reid(child, suffix)

        reid(entry, f"x{k}")
        experience["children"].append(entry)
    experience["children"][0]["children"][0]["runs"] = [{"text": LONG}]  # wraps
    last = experience["children"][-1]
    for n in range(14):  # long enough that this entry splits across the page break
        last["children"].append(
            {"id": f"{last['id']}.m{n}", "kind": "bullet", "runs": [{"text": f"Extra point {n}"}]}
        )
    style = jakes_sample.style_data()
    style["heading"] = {**style["heading"], "rule": "above"}
    return data, style


def _variant() -> tuple[dict[str, Any], dict[str, Any]]:
    style = jakes_sample.style_data()
    style["header"] = {**style["header"], "align": "left", "contact_lines": 2}
    style["heading"] = {**style["heading"], "case": "upper", "bold": True, "rule": "above"}
    style["links"] = {**style.get("links", {}), "style": "colored"}
    return jakes_sample.tree_data(), style


CASES = {
    "canonical": lambda: (jakes_sample.tree_data(), jakes_sample.style_data()),
    "variant": _variant,
    "two pages": _two_pages,
}


@pytest.fixture(scope="module", params=sorted(CASES))
def compiled(request: pytest.FixtureRequest, tectonic_bin: str) -> dict[str, Any]:
    data, style_data = CASES[request.param]()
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
        "data": data, "rendered": r, "plain": plain.pdf, "pdf": marked.pdf,
        "layout": build_layout(marked.aux, pages, 1), "case": request.param,
    }  # fmt: skip


def test_the_marks_change_nothing_on_the_page(compiled: dict[str, Any]) -> None:
    ours, plain = render_pages(compiled["pdf"]), render_pages(compiled["plain"])
    assert len(ours) == len(plain)
    assert all(ssim(a, b) >= 0.999 for a, b in zip(ours, plain, strict=True))
    norm = [" ".join(t.split()) for t in page_text(compiled["pdf"])]
    assert norm == [" ".join(t.split()) for t in page_text(compiled["plain"])]


def test_every_rendered_node_has_boxes(compiled: dict[str, Any]) -> None:
    layout: LayoutMap = compiled["layout"]
    assert set(layout.nodes) == set(compiled["rendered"].line_map)
    if compiled["case"] == "two pages":
        last = compiled["data"]["root"]["children"][2]["children"][-1]["id"]
        assert {b.p for b in layout.nodes[last]} == {0, 1}  # this entry crosses the break
        assert {b.p for b in layout.nodes["s2"]} == {0, 1}
        assert len(layout.nodes["s4"]) == 1


def _chars(pdf: bytes) -> list[list[tuple[float, float, float, float]]]:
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
                if right > left:
                    boxes.append((left, h - top, right, h - bottom))
            text.close()
            page.close()
            out.append(boxes)
        return out
    finally:
        doc.close()


def test_one_line_node_boxes_dont_cut_glyphs(compiled: dict[str, Any]) -> None:
    chars = _chars(compiled["pdf"])
    for node, boxes in compiled["layout"].nodes.items():
        if node not in compiled["rendered"].spans:
            continue
        for b in boxes:
            for x0, y0, x1, y1 in chars[b.p]:
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                if b.x0 <= cx <= b.x1 and b.y0 <= cy <= b.y1:
                    assert b.x0 - 0.5 <= x0
                    assert x1 <= b.x1 + 0.5
                    assert b.y0 - 0.5 <= y0
                    assert y1 <= b.y1 + 0.5, (node, b)


def _text_in(pdf: bytes, b: Box) -> str:
    doc = pdfium.PdfDocument(pdf)
    try:
        page = doc[b.p]
        h = page.get_height()
        text = page.get_textpage()
        out = text.get_text_bounded(left=b.x0, bottom=h - b.y1, right=b.x1, top=h - b.y0)
        text.close()
        page.close()
        return " ".join(out.split())
    finally:
        doc.close()


def test_bullet_boxes_hold_their_own_text(compiled: dict[str, Any]) -> None:
    layout: LayoutMap = compiled["layout"]
    for section in compiled["data"]["root"]["children"][1:]:
        for entry in section.get("children", []):
            for bullet in entry.get("children", []):
                if bullet.get("kind") != "bullet":
                    continue
                words = bullet["runs"][0]["text"].split()
                text = " ".join(_text_in(compiled["pdf"], b) for b in layout.nodes[bullet["id"]])
                assert " ".join(words[:4]) in text
                assert words[-1].rstrip(".") in text


def _inside(child: Box, parents: list[Box]) -> bool:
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
                assert _inside(box, nodes[section["id"]]), (entry["id"], box)
            for child in entry.get("children", []):
                for box in nodes.get(child["id"], []):
                    assert _inside(box, nodes[entry["id"]]), (child["id"], box)

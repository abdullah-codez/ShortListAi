"""Layout map (M1-T5, D-56): instrumentation, adapter spans and box geometry, without Tectonic."""

import pytest

from shortlist.adapters.escape import escape_latex
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.layout import (
    PT_TO_BP,
    SP_TO_BP,
    Box,
    LayoutError,
    PageSize,
    build_layout,
    instrument,
)
from shortlist.compile.scan import scan
from tests import jakes_sample

LETTER = [PageSize(w=612, h=792)]


def rendered():  # type: ignore[no-untyped-def]
    return JakesAdapter().render(jakes_sample.tree(), jakes_sample.style())


def test_jakes_reports_a_span_for_every_one_line_node() -> None:
    r = rendered()
    one_line = {n for n, (a, b) in r.line_map.items() if a == b}
    assert set(r.spans) == one_line


def test_each_span_covers_exactly_its_nodes_content() -> None:
    r = rendered()
    lines = r.tex.split("\n")
    for node_id, (start, end) in r.spans.items():
        content = lines[r.line_map[node_id][0] - 1][start:end]
        assert content
        assert content.strip() == content  # no stray spaces
        assert "%@" not in content
    data = jakes_sample.tree_data()
    bullet = data["root"]["children"][2]["children"][0]["children"][0]
    start, end = r.spans[bullet["id"]]
    line = lines[r.line_map[bullet["id"]][0] - 1]
    assert line[start:end] == escape_latex(bullet["runs"][0]["text"])
    contact = data["root"]["children"][0]["children"][0]
    start, end = r.spans[contact["id"]]
    assert lines[r.line_map[contact["id"]][0] - 1][start:end] == escape_latex(
        contact["fields"]["text"]
    )


def test_instrumenting_keeps_every_line_and_marks_the_spans() -> None:
    r = rendered()
    marked = instrument(r.tex, r.spans)
    before, after = r.tex.split("\n"), marked.split("\n")
    assert len(after) == len(before)
    line_no, _ = r.line_map["s2.e1.b1"]
    start, end = r.spans["s2.e1.b1"]
    content = before[line_no - 1][start:end]
    assert f"\\slstart{{s2.e1.b1}}{content}\\slstop{{s2.e1.b1}}" in after[line_no - 1]
    begin, finish = r.line_map["s2.e1"]
    assert after[begin - 1] == "\\slbegin{s2.e1}%@begin:s2.e1"
    assert after[finish - 1] == "\\slend{s2.e1}%@end:s2.e1"
    assert any(line.startswith("\\usepackage{shortlist-marks}\\begin{document}") for line in after)
    assert scan(marked) == []  # the marks themselves pass the sandbox scan


def test_instrumenting_needs_a_document_and_spans_inside_their_lines() -> None:
    with pytest.raises(LayoutError, match="begin"):
        instrument("x %@n:a", {"a": (0, 1)})
    tex = "\\begin{document}\nabc %@n:a\n\\end{document}"
    with pytest.raises(LayoutError, match="outside"):
        instrument(tex, {"a": (0, 99)})
    with pytest.raises(LayoutError, match="without a marker"):
        instrument(tex, {"ghost": (0, 1)})


# ------------------------------------------------------------------ geometry from synthetic marks


def _pt(bp: float) -> str:
    return f"{bp / PT_TO_BP:.5f}pt"


def _pos(node: str, kind: str, page: int, x: float, y: float, size: float = 10) -> str:
    """A savepos label at (x, y) bp from the top-left of a 792 bp page."""
    posx, posy = round(x / SP_TO_BP), round((792 - y) / SP_TO_BP)
    return (
        f"\\zref@newlabel{{sl:{node}:{kind}}}{{\\posx{{{posx}}}\\posy{{{posy}}}"
        f"\\abspage{{{page}}}\\slsz{{{size / PT_TO_BP:.5f}}}\\sllw{{{_pt(500)}}}}}"
    )


GEOMETRY = (
    f"\\zref@newlabel{{sl:@geometry}}{{\\slleft{{{_pt(36)}}}\\sltop{{{_pt(36)}}}"
    f"\\slwidth{{{_pt(540)}}}\\slheight{{{_pt(720)}}}}}"
)


def _near(box: Box, p: int, x0: float, y0: float, x1: float, y1: float) -> bool:
    got = (box.p, box.x0, box.y0, box.x1, box.y1)
    return got[0] == p and all(
        abs(a - b) <= 0.15 for a, b in zip(got[1:], (x0, y0, x1, y1), strict=True)
    )


def test_a_one_line_node_spans_its_content() -> None:
    aux = "\n".join([GEOMETRY, _pos("b1", "s", 1, 70, 200), _pos("b1", "x", 1, 300, 200)])
    (box,) = build_layout(aux, LETTER, 3).nodes["b1"]
    assert _near(box, 0, 70, 200 - 7.8, 300, 200 + 2.6)


def test_a_wrapped_node_spans_the_full_measure() -> None:
    aux = "\n".join([GEOMETRY, _pos("b1", "s", 1, 70, 200), _pos("b1", "x", 1, 120, 212)])
    (box,) = build_layout(aux, LETTER, 3).nodes["b1"]
    assert _near(box, 0, 70, 192.2, 576, 214.6)  # to the text area's right edge


def test_a_block_runs_to_the_next_paragraph_and_splits_at_pages() -> None:
    two = LETTER * 2
    aux = "\n".join([GEOMETRY, _pos("s2", "b", 1, 36, 600), _pos("s2", "e", 2, 36, 100)])
    first, second = build_layout(aux, two, 1).nodes["s2"]
    assert _near(first, 0, 36, 592.2, 576, 756)
    assert _near(second, 1, 36, 36, 576, 92.2)


def test_a_block_open_at_the_end_closes_at_the_last_pages_content() -> None:
    """The end-of-document mark is written before the last page ships, so its page and height
    can be stale; the block ends at the last glyph of the last page instead (D-56)."""
    close = f"\\zref@newlabel{{sl:s4:e}}{{\\slpage{{1}}\\sltotal{{{_pt(900)}}}}}"
    aux = "\n".join([GEOMETRY, _pos("s4", "b", 1, 36, 400), _pos("s4x", "b", 2, 36, 100),
                     close, close.replace("s4:e", "s4x:e")])  # fmt: skip
    ink = [(40.0, 420.0, 50.0, 430.0), (40.0, 100.0, 50.0, 300.0)]
    glyphs = [[(ink[0], ink[0])], [(ink[1], ink[1])]]
    layout = build_layout(aux, LETTER * 2, 1, glyphs)
    first, second = layout.nodes["s4"]
    assert (first.p, second.p, second.y1) == (0, 1, 300)
    (only,) = layout.nodes["s4x"]
    assert _near(only, 1, 36, 92.2, 576, 300)


def test_a_block_grows_to_hold_a_large_first_line() -> None:
    aux = "\n".join([GEOMETRY, _pos("h", "b", 1, 36, 52.5), _pos("h", "e", 1, 36, 100)])
    (box,) = build_layout(
        aux, LETTER, 1, [[((240.0, 35.8, 300.0, 58.0), (240.0, 35.8, 300.0, 58.0))]]
    ).nodes["h"]
    assert box.y0 == 35.8  # the 24 pt name sticks out above the 10 pt anchor


def test_a_raw_node_without_its_own_paragraph_gets_no_box() -> None:
    aux = "\n".join([GEOMETRY, _pos("r", "b", 1, 36, 86), _pos("r", "e", 1, 36, 86)])
    assert "r" not in build_layout(aux, LETTER, 1).nodes


def test_a_gap_on_the_next_page_isnt_a_box() -> None:
    aux = "\n".join([GEOMETRY, _pos("s2", "b", 1, 36, 600), _pos("s2", "e", 2, 36, 40)])
    assert len(build_layout(aux, LETTER * 2, 1).nodes["s2"]) == 1  # 36..32.2: a sliver, dropped


def test_unmatched_marks_give_no_box_and_missing_geometry_fails() -> None:
    aux = "\n".join([GEOMETRY, _pos("b1", "s", 1, 70, 200)])
    assert build_layout(aux, LETTER, 1).nodes == {}
    with pytest.raises(LayoutError, match="geometry"):
        build_layout(_pos("b1", "s", 1, 70, 200), LETTER, 1)


def test_the_map_has_the_studio_shape() -> None:
    aux = "\n".join([GEOMETRY, _pos("b1", "s", 1, 70, 200), _pos("b1", "x", 1, 300, 200)])
    dumped = build_layout(aux, LETTER, 7).model_dump(mode="json")
    assert dumped["version"] == 7
    assert dumped["pages"] == [{"w": 612.0, "h": 792.0}]
    assert set(dumped["nodes"]["b1"][0]) == {"p", "x0", "y0", "x1", "y1"}


def test_a_block_grows_to_hold_a_line_pushed_below_the_text_area() -> None:
    aux = "\n".join([
        GEOMETRY, _pos("e1", "b", 1, 36, 700), _pos("e1", "e", 2, 36, 100),
        _pos("b9", "s", 1, 70, 759), _pos("b9", "x", 1, 120, 759),
    ])  # fmt: skip
    first, _ = build_layout(aux, LETTER * 2, 1).nodes["e1"]
    assert abs(first.y1 - (759 + 2.6)) < 0.15

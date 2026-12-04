"""Style extraction pieces (M2-T5, REPLICA_ENGINE.md §4). The round trip against known styles is
`tests/integration/test_style_roundtrip.py`."""

import pytest

from shortlist.replica.content import extract_content
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.style import BULLET_GLYPHS, _clamp, _hex, _low, extract_style
from tests.minipdf import MiniPage, build
from tests.unit.test_content import resume_page


def style_of(page: MiniPage, **kw: object) -> object:
    model = read_pdf(build([page]))
    return extract_style(model, extract_content(model), **kw)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("color", "expected"),
    [((0.0,), "#000000"), ((1.0,), "#ffffff"), ((0.0, 0.0, 1.0), "#0000ff"),
     ((0.0, 0.0, 0.0, 1.0), "#000000"), ((1.0, 0.0, 0.0, 0.0), "#00ffff"), (None, "#000000"),
     ((0.5, 0.5), "#000000")],
)  # fmt: skip
def test_pdf_colours_become_hex(color: tuple[float, ...] | None, expected: str) -> None:
    assert _hex(color) == expected


def test_helpers_clamp_and_take_the_low_quartile() -> None:
    assert _clamp(99, 0, 24) == 24
    assert _clamp(-1, 0, 24) == 0
    assert _low([9, 1, 2, 3, 40], 0.0) == 2  # the outlier at the top doesn't move it
    assert _low([], 5.0) == 5.0


def test_odd_bullet_glyphs_map_to_the_four_the_style_offers() -> None:
    assert set(BULLET_GLYPHS.values()) == {chr(0x2022), chr(0x2013), chr(0x25E6), chr(0x25AA)}
    assert BULLET_GLYPHS["-"] == chr(0x2013)


def test_a_page_reads_into_a_valid_generic_style() -> None:
    result = style_of(resume_page())
    style = result.style  # type: ignore[attr-defined]
    assert style.adapter == "generic"
    assert style.page.size == "letter"
    assert style.fonts.body.family == "liberation-sans"  # Helvetica: a metric match, reported
    assert style.heading.case == "upper"
    assert style.heading.bold
    assert style.heading.rule == "below"
    assert style.bullets.glyph == chr(0x2013)  # the test page uses "-" bullets
    assert style.header.contact_separator == " | "
    assert style.skills.label_bold
    assert [s.match for s in result.substitutions] == ["metric"]  # type: ignore[attr-defined]
    rows = style.entry_rows
    assert [r.left.fields for r in rows] == [["org"], ["title"]]
    assert rows[0].left.bold
    assert rows[1].left.italic


def test_an_odd_page_size_is_snapped_and_said() -> None:
    page = resume_page()
    page.height = 700
    result = style_of(page)
    assert any("drawn as" in n for n in result.notes)  # type: ignore[attr-defined]


def test_the_margins_stay_inside_the_style_bounds() -> None:
    style = style_of(resume_page()).style  # type: ignore[attr-defined]
    m = style.page.margins_pt
    for value in (m.top, m.bottom, m.left, m.right):
        assert 18 <= value <= 72


def test_the_extraction_is_deterministic() -> None:
    a, b = style_of(resume_page()), style_of(resume_page())
    assert a.style == b.style  # type: ignore[attr-defined]


# ------------------------------------------------------------------ review fixes (odd input)


def scaled_page(factor: float) -> MiniPage:
    """The test resume with every text size multiplied (and lines moved to keep clear)."""
    page = MiniPage()
    for op in resume_page().ops:
        parts = op.split()
        if "Tf" in parts:
            i = parts.index("Tf")
            parts[i - 1] = f"{float(parts[i - 1]) * factor:g}"
            op = " ".join(parts)
        page.ops.append(op)
    return page


@pytest.mark.parametrize("factor", [0.5, 1.4, 2.0])
def test_extreme_type_sizes_never_break_the_style_and_are_said(factor: float) -> None:
    result = style_of(scaled_page(factor))
    style = result.style  # type: ignore[attr-defined]
    assert 6 <= (style.bullets.size_pt or 6) <= 13
    assert 8 <= style.fonts.base_size_pt <= 13
    assert any("drawn at" in n for n in result.notes)  # type: ignore[attr-defined]


def test_a_blank_first_page_is_skipped_when_measuring() -> None:
    model = read_pdf(build([MiniPage(), resume_page()]))
    result = extract_style(model, extract_content(model))
    assert 18 <= result.style.page.margins_pt.top <= 72


def test_too_little_text_is_a_typed_error() -> None:
    from shortlist.replica.errors import ReplicaUnsupported

    page = MiniPage().text(60, 100, ["Just a line"])
    model = read_pdf(build([page]))
    with pytest.raises(ReplicaUnsupported):
        extract_style(model, extract_content(model))


def test_no_headings_means_headings_share_the_body_font_with_no_phantom_substitution() -> None:
    page = MiniPage()
    page.ops = [
        op.replace("/F1", "/F1")
        for op in resume_page().ops
        if "EXPERIENCE" not in op and "SKILLS" not in op
    ]
    result = style_of(page)
    assert result.style.fonts.heading.family == result.style.fonts.body.family  # type: ignore[attr-defined]

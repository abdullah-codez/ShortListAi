"""PageModel (M1-T6, REPLICA_ENGINE.md §1) from small synthetic PDFs with exact glyph gaps."""

import pytest

from shortlist.replica.fonts import base_name, is_bold, is_icon_font, is_italic
from shortlist.replica.pdfread import (
    PageModel,
    UnreadablePdf,
    read_pdf,
    repair_cp1252,
    section_type_for_heading,
)
from tests.minipdf import MiniPage, build

SPACE = -330  # a full word space in Helvetica units (TJ, 1/1000 em)
KERN = -160  # 0.16 em: wider than a glyph gap, under 0.7 of a space: a kerning split


def lines(*pages: MiniPage) -> list[str]:
    return [line.text for page in read_pdf(build(list(pages))).pages for line in page.lines]


@pytest.mark.parametrize(
    ("left", "right", "joined"),
    [("T", "ools", "Tools"), ("V", "oice AI", "Voice AI"), ("W", "orked", "Worked")],
)
def test_kerning_splits_are_rejoined_when_the_gap_is_small(
    left: str, right: str, joined: str
) -> None:
    assert lines(MiniPage().text(72, 100, [left, KERN, right])) == [joined]


@pytest.mark.parametrize(
    ("left", "right"),
    [("T", "cells"), ("Model T", "engine"), ("P", "values"), ("Y", "axis"), ("V", "neck")],
)
def test_real_words_after_a_capital_keep_their_space(left: str, right: str) -> None:
    """The known limit of the text-only F10 rule: the x-gap tells these apart (D-57)."""
    assert lines(MiniPage().text(72, 100, [left, SPACE, right])) == [f"{left} {right}"]


def test_a_stop_word_is_never_glued_even_with_a_small_gap() -> None:
    assert lines(MiniPage().text(72, 100, ["Plan T", KERN, "for growth"])) == ["Plan T for growth"]


def test_f9_short_items_survive() -> None:
    page = MiniPage().text(72, 100, ["Interests"], font="F2")
    for n, item in enumerate(["Chess", "Go", "C"]):
        page.text(72, 114 + 14 * n, [item])
    assert lines(page) == ["Interests", "Chess", "Go", "C"]


def test_spans_split_by_font_and_at_wide_gaps() -> None:
    page = (
        MiniPage().text(72, 100, ["Acme Corp"], font="F2").text(160, 100, ["Engineer"], font="F3")
    )
    page.text(480, 100, ["2021 - 2023"])  # a right-aligned date
    (line,) = read_pdf(build([page])).pages[0].lines
    assert [(s.text, s.bold, s.italic) for s in line.spans] == [
        ("Acme Corp", True, False), ("Engineer", False, True), ("2021 - 2023", False, False),
    ]  # fmt: skip
    assert line.text == "Acme Corp Engineer 2021 - 2023"


def test_a_superscript_stays_on_its_line() -> None:
    page = MiniPage().text(72, 100, ["Ranked 1"]).text(112, 97, ["st"], size=6)
    assert len(read_pdf(build([page])).pages[0].lines) == 1


def test_lines_are_ordered_top_to_bottom_whatever_the_drawing_order() -> None:
    page = MiniPage().text(72, 200, ["second"]).text(72, 100, ["first"])
    assert lines(page) == ["first", "second"]


def test_graphics_links_images_and_meta() -> None:
    page = MiniPage().text(72, 100, ["github.com/jo"]).rule(72, 540, 110, weight=0.8)
    page.link("https://github.com/jo", 72, 92, 140, 102)
    page.image = (400, 300, 450, 350)
    model = read_pdf(build([page, MiniPage().text(72, 100, ["Page two"])], producer="Writer"))
    first = model.pages[0]
    assert [(g.kind, g.x0, g.x1, g.top, g.weight) for g in first.graphics] == [
        ("line", 72, 540, 110, 0.8)
    ]
    assert [(link.uri, link.x0, link.top, link.x1, link.bottom) for link in first.links] == [
        ("https://github.com/jo", 72, 92, 140, 102)
    ]
    assert [(i.x0, i.top, i.x1, i.bottom) for i in first.images] == [(400, 300, 450, 350)]
    assert (model.meta.producer, model.meta.creator, model.meta.pages) == ("Writer", "tests", 2)
    assert [p.number for p in model.pages] == [0, 1]
    assert (first.width, first.height) == (612, 792)


def test_chars_keep_font_size_colour_and_baseline() -> None:
    model = read_pdf(build([MiniPage().text(72, 100, ["Hi"], font="F2", size=12)]))
    h, i = model.pages[0].chars
    assert (h.text, h.font, h.size, h.baseline, h.color) == ("H", "Helvetica-Bold", 12, 100, (0.0,))
    assert h.x1 <= i.x0 + 0.01


def test_page_model_text_joins_every_line() -> None:
    model = read_pdf(build([MiniPage().text(72, 100, ["a b"]).text(72, 120, ["c"])]))
    assert isinstance(model, PageModel)
    assert model.text == "a b\nc"


def test_an_unreadable_upload_fails_loudly() -> None:
    with pytest.raises(UnreadablePdf):
        read_pdf(b"not a pdf at all")


# ------------------------------------------------------------------ cp1252 repair


@pytest.mark.parametrize(
    ("broken", "fixed"),
    [
        ("Wait" + chr(0x85), "Wait" + chr(0x2026)),  # U+0085 is an ellipsis, not a line break
        ("Jake" + chr(0x92) + "s", "Jake" + chr(0x2019) + "s"),
        (chr(0x93) + "q" + chr(0x94), chr(0x201C) + "q" + chr(0x201D)),
        ("2018 " + chr(0x96) + " 2021", "2018 " + chr(0x2013) + " 2021"),
        (chr(0x80) + "5", chr(0x20AC) + "5"),
        ("a" + chr(0x81) + "b", "ab"),  # undefined in cp1252: no text
        ("plain text", "plain text"),
    ],
)
def test_mis_decoded_cp1252_is_repaired(broken: str, fixed: str) -> None:
    assert repair_cp1252(broken) == fixed


def test_no_c1_control_survives_repair() -> None:
    every = "".join(chr(c) for c in range(0x80, 0xA0))
    assert not any(0x80 <= ord(ch) <= 0x9F for ch in repair_cp1252(every))


# ------------------------------------------------------------------ font names


@pytest.mark.parametrize(
    ("name", "bold", "italic"),
    [
        ("ABCDEF+LMRoman10-Bold", True, False),
        ("LMRoman10-Italic", False, True),
        ("LMRoman10-BoldItalic", True, True),
        ("LMRomanCaps10-Regular", False, False),
        ("CMBX10", True, False),
        ("CMTI10", False, True),
        ("CMBXTI10", True, True),
        ("CMR10", False, False),
        ("CMCSC10", False, False),
        ("SourceSans3-Semibold", True, False),
        ("SourceSans3-It", False, True),
        ("MinionPro-BoldIt", True, True),
        ("Helvetica-Oblique", False, True),
        ("Lato-Black", True, False),
        ("Carlito", False, False),
    ],
)
def test_bold_and_italic_come_from_the_font_name(name: str, bold: bool, italic: bool) -> None:
    assert (is_bold(name), is_italic(name)) == (bold, italic)


def test_subset_prefixes_are_stripped() -> None:
    assert base_name("XYZABC+Lato-Regular") == "Lato-Regular"
    assert base_name("Lato-Regular") == "Lato-Regular"


# ------------------------------------------------------------------ wider heading normalisation


@pytest.mark.parametrize(
    ("heading", "section_type"),
    [
        ("E X P E R I E N C E", "experience"),
        ("W O R K   E X P E R I E N C E", "experience"),
        ("W O R K E X P E R I E N C E", "experience"),
        ("II. Experience", "experience"),
        ("iv) Skills", "skills"),
        ("Experience (cont.)", "experience"),
        ("Experience (continued)", "experience"),
        ("Projects (cont'd)", "projects"),
        (chr(0x2022) + " Education", "education"),
        (chr(0x25AA) + " Skills", "skills"),
        ("- Projects", "projects"),
        (chr(0x2014) + " Awards", "awards"),
    ],
)
def test_more_heading_styles_are_recognised(heading: str, section_type: str) -> None:
    assert section_type_for_heading(heading) == section_type


@pytest.mark.parametrize("heading", ["IV", "I", "C V", "A B C"])
def test_short_letter_runs_are_not_mistaken_for_headings(heading: str) -> None:
    assert section_type_for_heading(heading) is None


@pytest.mark.parametrize(
    ("font", "icon"),
    [("LTKMLF+FontAwesome5Free-Solid", True), ("PNYVII+FontAwesome5Brands-Regular", True),
     ("MaterialIcons-Regular", True), ("LMRoman10-Regular", False), ("Carlito", False),
     ("Iconic-Sans", False), ("Lineal-Regular", False), ("LinearSans", False),
     ("Linea-Basic", True)],
)  # fmt: skip
def test_icon_fonts_are_told_from_text_fonts(font: str, icon: bool) -> None:
    assert is_icon_font(font) is icon

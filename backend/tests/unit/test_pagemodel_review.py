"""PageModel: fixes from the M1-T6 fidelity review (D-57)."""

import pytest

from shortlist.replica.fonts import is_bold, is_italic
from shortlist.replica.pdfread import RejectedPdf, clean_glyph_text, read_pdf
from tests.minipdf import MiniPage, build


def lines(*pages: MiniPage) -> list[str]:
    return [line.text for page in read_pdf(build(list(pages))).pages for line in page.lines]


def test_tracked_text_without_space_glyphs_keeps_its_word_breaks() -> None:
    """B1: 0.3 em letter-spacing, words 0.9 em apart (a tracked name)."""
    assert lines(MiniPage().text(72, 100, ["JOHN", -900, "SMITH"], tracking=3)) == ["JOHN SMITH"]


def test_tracked_text_with_space_glyphs_uses_them() -> None:
    page = MiniPage().text(72, 100, ["Senior Product Designer"], tracking=1.5)
    assert lines(page) == ["Senior Product Designer"]


def test_fake_bold_drawn_twice_reads_once() -> None:
    """B3: the same word drawn twice 0.3 pt apart."""
    page = MiniPage().text(72, 100, ["Skills"], font="F2").text(72.3, 100, ["Skills"], font="F2")
    assert lines(page) == ["Skills"]


def test_the_baseline_sits_in_its_line_whatever_the_mediabox_origin() -> None:
    """H1: a MediaBox that doesn't start at 0."""
    page = MiniPage(origin_y=100).text(72, 100, ["Hello world"])
    (line,) = read_pdf(build([page])).pages[0].lines
    assert line.top <= line.baseline <= line.bottom


def test_rotated_text_is_counted_not_mixed_into_lines() -> None:
    """H2: a vertical sidebar."""
    page = MiniPage().text(72, 100, ["Body text"]).text(560, 600, ["Sidebar"], vertical=True)
    (model_page,) = read_pdf(build([page])).pages
    assert [line.text for line in model_page.lines] == ["Body text"]
    assert model_page.rotated_glyphs == len("Sidebar")


def test_a_rotated_page_is_counted_not_read() -> None:
    (model_page,) = read_pdf(build([MiniPage(rotate=90).text(72, 100, ["Hello"])])).pages
    assert model_page.lines == []
    assert model_page.rotated_glyphs == 5


def test_more_than_ten_pages_is_refused() -> None:
    """M1: SECURITY.md's page limit, checked before any page is read."""
    with pytest.raises(RejectedPdf, match="11 pages"):
        read_pdf(build([MiniPage().text(72, 100, [f"p{n}"]) for n in range(11)]))


def test_a_raised_superscript_joins_its_line() -> None:
    """A 6 pt "st" raised 6 pt above a 10 pt line belongs to that line."""
    page = MiniPage().text(72, 100, ["Ranked 1"]).text(116, 94, ["st"], size=6)  # after "1"
    (line,) = read_pdf(build([page])).pages[0].lines
    assert line.baseline == 100
    assert line.text.startswith("Ranked 1")


def test_only_web_mail_and_phone_links_are_kept() -> None:
    page = MiniPage().text(72, 100, ["click"]).link("javascript:alert(1)", 72, 92, 100, 102)
    page.link("file:///etc/passwd", 72, 92, 100, 102).link("https://x.com", 72, 92, 100, 102)
    assert [link.uri for link in read_pdf(build([page])).pages[0].links] == ["https://x.com"]


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("o" + chr(0xFB03) + "ce", "office"),  # ffi ligature
        (chr(0xFB01) + "ght", "fight"),
        ("full" + chr(0x2010) + "stack", "full-stack"),
        ("on" + chr(0x2011) + "campus", "on-campus"),
        (chr(0xF0B7), chr(0x2022)),  # Symbol-font bullet
        ("a" + chr(0x200B) + "b" + chr(0x202E) + "c" + chr(0x00AD), "abc"),
    ],
)
def test_glyph_text_is_what_a_reader_sees(raw: str, clean: str) -> None:
    """B2 and M5."""
    assert clean_glyph_text(raw) == clean


@pytest.mark.parametrize(
    ("name", "bold", "italic"),
    [
        ("SFBX1000", True, False), ("SFTI1000", False, True), ("SFBI1000", True, True),
        ("SFRM1000", False, False), ("NimbusRomNo9L-Medi", True, False),
        ("NimbusRomNo9L-ReguItal", False, True), ("NimbusRomNo9L-MediItal", True, True),
        ("NimbusRomNo9L-Regu", False, False), ("BlackHanSans-Regular", False, False),
        ("Futura-Itc", False, False), ("TimesNewRomanPS-BoldMT", True, False),
        ("Arial,Bold", True, False), ("CMSY10", False, False),
    ],
)  # fmt: skip
def test_more_font_name_styles(name: str, bold: bool, italic: bool) -> None:
    """M3: cm-super, URW, and family names that only look like styles."""
    assert (is_bold(name), is_italic(name)) == (bold, italic)


def test_small_text_under_a_line_stays_its_own_line() -> None:
    """Re-review N1: a 7 pt meta line 8.4 pt under a 10 pt title is a line, not a superscript."""
    page = MiniPage().text(72, 100, ["Senior Software Engineer"])
    page.text(72, 108.4, ["Remote, 2021 to 2023"], size=7)
    assert lines(page) == ["Senior Software Engineer", "Remote, 2021 to 2023"]


def test_a_small_caption_above_a_line_stays_its_own_line() -> None:
    page = MiniPage().text(72, 91.5, ["PHONE"], size=7).text(72, 100, ["1234567890"])
    assert lines(page) == ["PHONE", "1234567890"]


def test_dense_small_lines_stay_apart() -> None:
    page = MiniPage().text(72, 100, ["Body text"])
    for k in range(3):
        page.text(72, 110 + 8 * k, [f"small dense line {k}"], size=7)
    assert lines(page) == ["Body text"] + [f"small dense line {k}" for k in range(3)]


@pytest.mark.parametrize("size", [4, 4.5, 6])
def test_doubled_letters_survive_fake_bold_dedupe_at_small_sizes(size: float) -> None:
    """Re-review N2."""
    assert lines(MiniPage().text(72, 100, ["Hello Illinois 2011"], size=size)) == [
        "Hello Illinois 2011"
    ]


@pytest.mark.parametrize("word", ["SKILLS", "EXPERIENCE", "JOHN"])
@pytest.mark.parametrize("tracking", [1.5, 2, 3])
def test_a_tracked_single_word_stays_one_word(word: str, tracking: float) -> None:
    """Third re-review R1: evenly spaced gaps are tracking, not word breaks."""
    assert lines(MiniPage().text(72, 100, [word], tracking=tracking)) == [word]


def test_fine_print_keeps_doubled_letters_on_a_normal_page() -> None:
    """R2: the dedupe tolerance follows each glyph's size, not the page's."""
    page = MiniPage().text(72, 100, ["Body text at ten points"])
    page.text(72, 120, ["Hello Illinois 2011"], size=4)
    assert lines(page) == ["Body text at ten points", "Hello Illinois 2011"]


@pytest.mark.parametrize("name", ["Roboto-Medium", "Poppins-Medium", "Montserrat-MediumItalic"])
def test_medium_weight_is_not_bold(name: str) -> None:
    assert not is_bold(name)


def test_dedupe_is_linear_in_the_number_of_glyphs() -> None:
    """Fourth re-review P1: an upload of one repeated glyph mustn't stall the reader."""
    import time

    from shortlist.replica.pdfread import _dedupe

    chars = [{"text": "e", "fontname": "F", "size": 10.0, "x0": float(i % 500) * 6,
              "top": float(i // 500) * 12} for i in range(50_000)]  # fmt: skip
    started = time.perf_counter()
    assert len(_dedupe(chars + chars)) == 50_000  # every glyph drawn twice is kept once
    assert time.perf_counter() - started < 10.0  # quadratic would take minutes; loaded CI is slow

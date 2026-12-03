"""Tiering rules (REPLICA_ENGINE.md §2), in order, on hand-built PageModels."""

from shortlist.docmodel.pagemodel import Char, ImageBox, Line, Page, PageModel, PdfMeta, Span
from shortlist.replica.tiering import is_multi_column, tier_of

W, H = 612.0, 792.0


def line(
    x0: float, top: float, text: str = "Some words of a resume line", width: float = 0
) -> Line:
    x1 = x0 + (width or 6.0 * len(text))
    span = Span(text=text, font="LMRoman10-Regular", size=10, bold=False, italic=False, color=None,
                x0=x0, x1=x1, top=top, bottom=top + 10)  # fmt: skip
    return Line(spans=[span], baseline=top + 8, x0=x0, x1=x1, top=top, bottom=top + 10)


def chars(n: int) -> list[Char]:
    return [Char(text="a", font="F", size=10, x0=0, x1=5, top=0, bottom=10, baseline=8, color=None)
            for _ in range(n)]  # fmt: skip


def page(lines: list[Line], *, images: list[ImageBox] | None = None, glyphs: int = 400,
         rotated: int = 0, unreadable: int = 0, icons: int = 0) -> Page:  # fmt: skip
    return Page(number=0, width=W, height=H, chars=chars(glyphs), lines=lines, graphics=[],
                links=[], images=images or [], rotated_glyphs=rotated,
                unreadable_glyphs=unreadable, icon_glyphs=icons)  # fmt: skip


def model(*pages: Page) -> PageModel:
    return PageModel(meta=PdfMeta(producer=None, creator=None, pages=len(pages)), pages=list(pages))


class Fixed:
    def __init__(self, score: float) -> None:
        self.score = score

    def fingerprint(self, model: PageModel) -> float:
        return self.score


def one_column() -> list[Line]:
    """Headings at the margin, entry rows with right-aligned dates, indented bullets."""
    out: list[Line] = []
    for i in range(30):
        top = 60 + i * 22
        if i % 5 == 0:
            out.append(line(50, top, "SECTION HEADING"))
        elif i % 5 == 1:
            out.append(line(50, top, "Company name, a long entry title row", width=480))
        else:
            out.append(line(64, top, "Did a thing that mattered to people"))
    out.append(line(500, 82, "Jun 2020", width=50))  # a date on its own line, flush right
    return out


def two_columns() -> list[Line]:
    return [line(x, 60 + i * 22) for i in range(30) for x in (50, 330)]


def test_rules_run_in_the_spec_order() -> None:
    jakes = [Fixed(0.95)]
    assert tier_of(model(page(one_column(), glyphs=50)), jakes).tier == "C"  # scanned
    assert "rotated" in (tier_of(model(page(one_column(), rotated=3)), jakes).reason or "")
    three = model(page(one_column()), page(one_column()), page(one_column()))
    assert "3 pages" in (tier_of(three, jakes).reason or "")
    photo = ImageBox(x0=450, x1=560, top=40, bottom=180)  # 110 x 140 pt: 3.2% of the page
    assert tier_of(model(page(one_column(), images=[photo])), jakes).tier == "A"
    banner = ImageBox(x0=0, x1=W, top=0, bottom=120)  # 15% of the page
    assert "images" in (tier_of(model(page(one_column(), images=[banner])), jakes).reason or "")
    assert "column" in (tier_of(model(page(two_columns())), jakes).reason or "")
    assert tier_of(model(page(one_column())), jakes).tier == "A"
    assert tier_of(model(page(one_column())), [Fixed(0.5)]).tier == "B"


def test_indented_bullets_and_flush_right_dates_are_not_columns() -> None:
    assert not is_multi_column(page(one_column()))
    assert is_multi_column(page(two_columns()))


def test_a_sidebar_only_at_the_top_is_not_a_column() -> None:
    lines = [line(50, 60 + i * 22) for i in range(30)] + [line(330, 60 + i * 10) for i in range(8)]
    assert not is_multi_column(page(lines))  # 8 of 38 lines, overlapping 10% of the height


def test_icon_font_glyphs_do_not_make_a_resume_unreadable() -> None:
    """FontAwesome marks in a contact line have no text to lose (real resumes, M2-T1); an
    unmapped glyph in a text font still does."""
    jakes = [Fixed(0.95)]
    assert tier_of(model(page(one_column(), icons=3)), jakes).tier == "A"
    assert tier_of(model(page(one_column(), icons=3, unreadable=1)), jakes).tier == "C"


def test_a_page_mostly_in_an_icon_font_is_not_trusted() -> None:
    jakes = [Fixed(0.95)]
    result = tier_of(model(page(one_column(), glyphs=400, icons=60)), jakes)
    assert result.tier == "C"
    assert "icon font" in (result.reason or "")

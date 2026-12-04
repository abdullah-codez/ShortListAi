"""Tier B build with the one-pass page adjustment, and the side-by-side report (M2-T6r)."""

from collections.abc import Callable

import pytest

from shortlist.adapters.generic.render import GenericAdapter
from shortlist.compile.pages import png_bytes, render_pages
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.replica.build import MAX_COMPILES, build_tier_b, tighten
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.report import PagePair, ReportItem, render_report
from tests.minipdf import MiniPage, build
from tests.unit.test_content import resume_page


def original_model(*pages: MiniPage):  # type: ignore[no-untyped-def]
    return read_pdf(build(list(pages)))


def fake_compiler(pages_for: Callable[[StyleSpec], int]):  # type: ignore[no-untyped-def]
    """A compile that renders for real (so the tree and style are exercised) but reports a page
    count of our choosing from the style, and counts its calls."""
    calls: list[StyleSpec] = []

    def compile_pdf(tree: ContentTree, style: StyleSpec) -> bytes:
        GenericAdapter().render(tree, style)  # the adapter must accept what extraction produced
        calls.append(style)
        return b"%PDF-fake-" + str(pages_for(style)).encode()

    def pages_of(pdf: bytes) -> int:
        return int(pdf.rsplit(b"-", 1)[1])

    return compile_pdf, pages_of, calls


def test_a_matching_replica_takes_one_compile_and_is_ready() -> None:
    model = original_model(resume_page())
    compile_pdf, pages_of, calls = fake_compiler(lambda s: 1)
    out = build_tier_b(model, compile_pdf=compile_pdf, pages_of=pages_of)
    assert (out.compiles, out.adjusted, out.status) == (1, False, "ready")
    assert out.tree is not None
    assert out.style is not None
    assert len(calls) == 1


def test_too_many_pages_tighten_once_and_keep_the_better_result() -> None:
    model = original_model(resume_page())
    compile_pdf, pages_of, calls = fake_compiler(
        lambda s: 2 if s.spacing.section_gap_pt >= 10 else 1
    )
    first = build_tier_b(model, compile_pdf=compile_pdf, pages_of=pages_of)
    assert first.style is not None
    assert len(calls) == 2  # the tightening pass, never a third compile
    assert first.compiles == MAX_COMPILES
    base = calls[0]
    assert first.style.spacing.section_gap_pt == tighten(base).spacing.section_gap_pt
    assert first.adjusted
    assert first.replica_pages == 1
    assert first.status == "ready"


def test_an_adjustment_that_does_not_help_is_not_kept() -> None:
    model = original_model(resume_page())
    compile_pdf, pages_of, calls = fake_compiler(lambda s: 2)
    out = build_tier_b(model, compile_pdf=compile_pdf, pages_of=pages_of)
    assert len(calls) == 2
    assert not out.adjusted
    assert out.style == calls[0]
    assert out.status == "needs_review"
    assert any("page(s)" in r for r in out.reasons)


def test_fewer_pages_than_the_original_is_flagged_not_adjusted() -> None:
    model = original_model(resume_page(), MiniPage().text(60, 100, ["Page two line one is here"]))
    compile_pdf, pages_of, calls = fake_compiler(lambda s: 1)
    out = build_tier_b(model, compile_pdf=compile_pdf, pages_of=pages_of)
    assert len(calls) == 1
    assert out.status == "needs_review"


def test_text_that_cannot_be_placed_goes_to_review_with_no_compile() -> None:
    prose = MiniPage()
    for i in range(12):
        prose.text(54, 120 + 14 * i, ["Dear reader, this is a plain line of running prose."])
    prose.text(230, 60, ["A Name"], size=20).text(150, 80, ["555-0142 | a@example.com"], size=9)
    compile_pdf, pages_of, calls = fake_compiler(lambda s: 1)
    out = build_tier_b(original_model(prose), compile_pdf=compile_pdf, pages_of=pages_of)
    assert out.status == "needs_review"
    assert not out.content.ok
    assert out.content.unplaced  # listed for the review screen
    assert any("no node holds" in r for r in out.reasons)  # the gate's own words reach the user
    assert len(out.missing) == len(out.content.unplaced)
    assert not out.can_accept
    assert calls == []  # nothing is compiled from a tree that lost text


def test_a_failing_compile_is_a_failed_build() -> None:
    def boom(tree: ContentTree, style: StyleSpec) -> bytes:
        raise RuntimeError("compile failed")

    with pytest.raises(RuntimeError):
        build_tier_b(original_model(resume_page()), compile_pdf=boom, pages_of=lambda b: 1)


def test_tighten_stays_inside_the_style_bounds() -> None:
    model = original_model(resume_page())
    compile_pdf, pages_of, calls = fake_compiler(lambda s: 1)
    build_tier_b(model, compile_pdf=compile_pdf, pages_of=pages_of)
    t = tighten(calls[0])
    assert t.page.margins_pt.top >= 18
    assert t.spacing.line_spread >= 0.8
    assert t.spacing.section_gap_pt <= calls[0].spacing.section_gap_pt


# ------------------------------------------------------------------ the report


def test_the_report_shows_pages_counts_and_missing_lines_and_escapes_everything() -> None:
    img = png_bytes(render_pages(build([resume_page()]), 50)[0])
    shown = ReportItem(
        "<script>x</script>", "needs_review", 1, 2, missing=["<b>line 7</b>"],
        notes=["a <i>note</i>"], pages=[PagePair(img, img), PagePair(None, img)],
    )  # fmt: skip
    hidden = ReportItem("item-3", "ready", 1, 1, pages=None)
    page = render_report([shown, hidden])
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert "&lt;b&gt;line 7" in page
    assert page.count("data:image/png;base64,") == 3  # only the shown item has pictures
    assert "no page" in page
    assert "differs" in page
    assert "2 items: 1 ready, 1 with the original" in page

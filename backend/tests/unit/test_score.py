"""The replica scorer and its report (M2-T6, REPLICA_ENGINE.md §6): synthetic pages only."""

import numpy as np
import pytest

from shortlist.compile.pages import png_bytes, render_pages
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.report import ReportImages, ReportItem, diff_image, render_report
from shortlist.replica.score import (
    SSIM_HEIGHT_PX,
    align_lines,
    mean_abs_dy,
    page_ssims,
    resize,
    score_replica,
    ssim,
)
from tests.minipdf import MiniPage, build
from tests.unit.test_content import resume_page

DPI = 150


def pdf_of(*pages: MiniPage) -> bytes:
    return build(list(pages))


def shifted(dy: float) -> MiniPage:
    """The test resume with every line moved down by dy."""
    page = resume_page()
    moved = MiniPage()
    moved.height = page.height
    for op in page.ops:
        moved.ops.append(_shift(op, dy))
    return moved


def _shift(op: str, dy: float) -> str:
    # ops carry "... a b c d x y Tm" for text and "w x y m x y l S" for rules: shift y downward
    parts = op.split()
    if "Tm" in parts:
        i = parts.index("Tm")
        parts[i - 1] = f"{float(parts[i - 1]) - dy:g}"
        return " ".join(parts)
    if parts and parts[-1] == "S":  # "w x y m x y l S"
        w, x0, y0, x1, y1 = (float(parts[i]) for i in (0, 2, 3, 5, 6))
        return f"{w:g} w {x0:g} {y0 - dy:g} m {x1:g} {y1 - dy:g} l S"
    return op


def score(a: bytes, b: bytes, tier: str = "B", **kw: object):  # type: ignore[no-untyped-def]
    return score_replica(
        read_pdf(a), read_pdf(b), render_pages(a, DPI), render_pages(b, DPI),
        tier=tier, **kw,  # type: ignore[arg-type]
    )  # fmt: skip


def test_a_document_scores_perfectly_against_itself() -> None:
    pdf = pdf_of(resume_page())
    s = score(pdf, pdf)
    assert (s.lines_matched_pct, s.lines_within_tol_pct) == (100.0, 100.0)
    assert s.p95_abs_dy_pt == 0.0
    assert s.ssim_min == 1.0
    assert s.page_count_match
    assert s.passed


def test_a_small_shift_passes_tier_b_but_not_tier_a() -> None:
    original, replica = pdf_of(resume_page()), pdf_of(shifted(2.5))
    assert score(original, replica, "B").lines_within_tol_pct == 100.0  # 2.5 pt <= 3 pt
    a = score(original, replica, "A")
    assert a.lines_within_tol_pct == 0.0  # 2.5 pt > 1 pt
    assert not a.passed
    assert 2.4 <= a.p95_abs_dy_pt <= 2.6


def test_a_large_shift_fails_and_names_the_offset() -> None:
    s = score(pdf_of(resume_page()), pdf_of(shifted(20)))
    assert not s.passed
    assert s.lines_matched_pct == 100.0  # every line found, just in the wrong place
    assert s.lines_within_tol_pct == 0.0
    assert s.ssim_min < 0.99


def test_a_missing_page_fails_even_if_the_text_matches() -> None:
    page = resume_page()
    one = pdf_of(page)
    two = pdf_of(page, MiniPage())
    s = score(one, two)
    assert not s.page_count_match
    assert not s.passed
    assert len(s.ssim_by_page) == 2  # the extra page is scored against a blank one


def test_a_reworded_line_is_a_miss_not_skipped() -> None:
    original = resume_page()
    other = resume_page()
    other.text(54, 345, ["An extra line the original lacks"])
    s = score(pdf_of(other), pdf_of(original))
    assert s.lines_matched_pct < 100.0
    assert s.lines_within_tol_pct < 100.0


def test_alignment_ignores_case_spacing_and_the_bullet_glyph() -> None:
    a, b = MiniPage(), MiniPage()
    a.text(54, 100, ["Built  A Thing"]).text(40, 120, ["-"]).text(60, 120, ["Wrote a report"])
    b.text(54, 100, ["built a thing"]).text(60, 120, ["Wrote a report"])
    pairs, total = align_lines(read_pdf(pdf_of(a)), read_pdf(pdf_of(b)))
    assert total == 2
    assert len(pairs) == 2


def test_the_calibration_objective_grows_with_the_shift_and_punishes_a_page_mismatch() -> None:
    base = read_pdf(pdf_of(resume_page()))
    assert mean_abs_dy(base, base) == 0.0
    assert 4.9 <= mean_abs_dy(base, read_pdf(pdf_of(shifted(5)))) <= 5.1
    longer = read_pdf(pdf_of(resume_page(), MiniPage()))
    assert mean_abs_dy(base, longer) >= 200.0


# ------------------------------------------------------------------ SSIM and resizing


def test_ssim_is_one_for_equal_images_and_falls_for_different_ones() -> None:
    rng = np.random.default_rng(0)
    a = rng.integers(0, 255, (60, 50)).astype(np.float64)
    assert ssim(a, a) == pytest.approx(1.0)
    assert ssim(a, 255 - a) < 0.5
    with pytest.raises(ValueError, match="sizes differ"):
        ssim(a, a[:, :40])


def test_resizing_keeps_thin_strokes_and_the_mean() -> None:
    page = np.full((400, 300), 255, dtype=np.uint8)
    page[100:101, :] = 0  # a one-pixel rule
    small = resize(page, 100, 75)
    assert small.shape == (100, 75)
    assert small.min() < 200  # the rule survived as a grey line, it wasn't dropped
    assert small.mean() == pytest.approx(page.mean(), rel=0.01)


def test_page_ssims_use_the_fixed_height_and_blank_missing_pages() -> None:
    page = render_pages(pdf_of(resume_page()), DPI)
    assert page_ssims(page, page) == [pytest.approx(1.0)]
    assert page_ssims(page, []) != [1.0]
    assert SSIM_HEIGHT_PX == 1000


# ------------------------------------------------------------------ report


def test_the_report_escapes_text_and_hides_images_when_asked() -> None:
    pdf = pdf_of(resume_page())
    s = score(pdf, pdf)
    img = render_pages(pdf, 50)[0]
    shown = ReportItem(
        "<script>x</script>", s,
        ReportImages(png_bytes(img), png_bytes(img), png_bytes(diff_image(img, img))),
        notes=["a <b>note</b>"],
    )  # fmt: skip
    hidden = ReportItem("private-1", s, None)
    page = render_report([shown, hidden])
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert "&lt;b&gt;note" in page
    assert page.count("data:image/png;base64,") == 3  # only the shown item has pictures
    assert "2 of 2 passed" in page


def test_the_diff_image_is_white_where_pages_agree() -> None:
    img = render_pages(pdf_of(resume_page()), 50)[0]
    assert (diff_image(img, img) == 255).all()
    assert diff_image(img, 255 - img).min() < 255

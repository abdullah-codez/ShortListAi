"""Generic adapter -> PDF -> style extraction (M2-T5): a rendered preset's style is read back.
Exact for fonts, sizes, case, rule, glyph, header and skills; within a tolerance for the spacing and
margins, which calibration (M2-T7) tunes."""

import json
from pathlib import Path
from typing import Any

import pytest

from shortlist.adapters.generic.presets import preset_style, presets
from shortlist.adapters.generic.render import GenericAdapter
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree
from shortlist.replica.content import extract_content
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.style import extract_style
from tests.paths import REPO_ROOT

pytestmark = pytest.mark.integration
ADAPTER = GenericAdapter()
SYNTH = REPO_ROOT / "corpus" / "replica" / "synthetic"
ITEMS = ("synth-jakes-0-0004", "synth-jakes-0-0012")
SPACING_TOLERANCE_PT = 3.0
MARGIN_TOLERANCE_PT = 3.0  # the first baseline sits inside the margin by the font's ascent


@pytest.mark.parametrize("preset", sorted(presets()))
@pytest.mark.parametrize("item", ITEMS)
def test_a_rendered_preset_style_reads_back(preset: str, item: str, tectonic_bin: str) -> None:
    truth = json.loads(Path(SYNTH / f"{item}.tree.json").read_text(encoding="utf-8"))
    want = preset_style(preset)
    tex = ADAPTER.render(ContentTree.model_validate(truth), want).tex
    pdf = compile_tex(
        tex, tectonic=tectonic_bin, timeout_s=300, assets={**ADAPTER.assets(want), **SUPPORT_ASSETS}
    ).pdf
    model = read_pdf(pdf)
    result = extract_style(model, extract_content(model))
    got: Any = result.style
    assert got.page.size == want.page.size
    for role in ("body", "heading", "name"):
        assert getattr(got.fonts, role).family == getattr(want.fonts, role).family
    assert (got.fonts.base_size_pt, got.fonts.name_size_pt, got.fonts.heading_size_pt) == (
        want.fonts.base_size_pt, want.fonts.name_size_pt, want.fonts.heading_size_pt,
    )  # fmt: skip
    for field in ("case", "bold", "rule"):
        assert getattr(got.heading, field) == getattr(want.heading, field)
    assert got.header.align == want.header.align
    assert got.header.contact_separator == want.header.contact_separator
    assert got.bullets.glyph == want.bullets.glyph
    assert got.skills == want.skills
    assert got.colors.heading == want.colors.heading
    assert got.links.style == want.links.style or want.links.style == "underline"
    assert [(r.left.fields, r.left.bold, r.left.italic) for r in got.entry_rows] == [
        (r.left.fields, r.left.bold, r.left.italic) for r in want.entry_rows
    ]  # fmt: skip
    for side in ("left", "right"):
        assert abs(getattr(got.page.margins_pt, side) - getattr(want.page.margins_pt, side)) <= 1.0
    for side in ("top", "bottom"):
        diff = abs(getattr(got.page.margins_pt, side) - getattr(want.page.margins_pt, side))
        assert diff <= MARGIN_TOLERANCE_PT
    total_got = got.spacing.section_gap_pt + got.heading.space_before_pt
    total_want = want.spacing.section_gap_pt + want.heading.space_before_pt
    assert abs(total_got - total_want) <= SPACING_TOLERANCE_PT
    assert abs(got.spacing.entry_gap_pt - want.spacing.entry_gap_pt) <= SPACING_TOLERANCE_PT
    assert abs(got.spacing.line_spread - want.spacing.line_spread) <= 0.05
    assert result.substitutions == []  # bundled fonts read back as exact matches

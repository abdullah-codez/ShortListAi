"""The whole replica chain before calibration (M2-T6): preset -> PDF -> extracted tree and style ->
generic replica -> score. Content and left edges must already match; baseline drift is what the
calibration loop (M2-T7) removes, so it is bounded here, not required to vanish."""

import json
from pathlib import Path

import pytest

from shortlist.adapters.generic.presets import preset_style, presets
from shortlist.adapters.generic.render import GenericAdapter
from shortlist.compile.pages import render_pages
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.replica.content import extract_content
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.score import score_replica
from shortlist.replica.style import extract_style
from tests.paths import REPO_ROOT

pytestmark = pytest.mark.integration
ADAPTER = GenericAdapter()
DPI = 150
ITEM = "synth-jakes-0-0004"


def build(tree: ContentTree, style: StyleSpec, tectonic: str) -> bytes:
    return compile_tex(
        ADAPTER.render(tree, style).tex, tectonic=tectonic, timeout_s=300,
        assets={**ADAPTER.assets(style), **SUPPORT_ASSETS},
    ).pdf  # fmt: skip


@pytest.mark.parametrize("preset", sorted(presets()))
def test_the_uncalibrated_replica_has_every_line_in_the_right_column(
    preset: str, tectonic_bin: str
) -> None:
    path = REPO_ROOT / "corpus" / "replica" / "synthetic" / f"{ITEM}.tree.json"
    truth = ContentTree.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
    original = build(truth, preset_style(preset), tectonic_bin)
    model = read_pdf(original)
    content = extract_content(model)
    assert content.tree is not None
    style = extract_style(model, content).style
    replica = build(content.tree, style, tectonic_bin)
    score = score_replica(
        model, read_pdf(replica), render_pages(original, DPI), render_pages(replica, DPI), tier="B"
    )
    assert score.lines_matched_pct == 100.0
    assert abs(score.median_dx_pt) <= 1.0
    assert score.page_count_match
    assert score.p95_abs_dy_pt < 20  # the drift calibration removes
    assert score.ssim_min > 0.5

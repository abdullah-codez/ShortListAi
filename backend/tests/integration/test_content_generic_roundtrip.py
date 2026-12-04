"""Generic adapter -> PDF -> generic extractor (M2-T3): the text a preset renders comes back as
written, so the Tier B path reads what the Tier B target writes. Synthetic people only."""

import json
from pathlib import Path

import pytest

from shortlist.adapters.generic.presets import preset_style, presets
from shortlist.adapters.generic.render import GenericAdapter
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree
from shortlist.replica.content import extract_content
from shortlist.replica.pdfread import read_pdf
from tests.paths import REPO_ROOT
from tests.unit.test_content_synth import flat

pytestmark = pytest.mark.integration
ADAPTER = GenericAdapter()
SYNTH = REPO_ROOT / "corpus" / "replica" / "synthetic"
ITEMS = ("synth-jakes-0-0001", "synth-jakes-0-0004", "synth-jakes-0-0012")


@pytest.mark.parametrize("preset", sorted(presets()))
@pytest.mark.parametrize("item", ITEMS)
def test_a_rendered_preset_reads_back(preset: str, item: str, tectonic_bin: str) -> None:
    truth = json.loads(Path(SYNTH / f"{item}.tree.json").read_text(encoding="utf-8"))
    style = preset_style(preset)
    tex = ADAPTER.render(ContentTree.model_validate(truth), style).tex
    pdf = compile_tex(
        tex,
        tectonic=tectonic_bin,
        timeout_s=300,
        assets={**ADAPTER.assets(style), **SUPPORT_ASSETS},
    ).pdf
    result = extract_content(read_pdf(pdf))
    assert result.tree is not None
    assert result.report.ok, result.report.problems
    got: list[tuple[str, ...]] = []
    want: list[tuple[str, ...]] = []
    flat(result.tree.model_dump(mode="json", exclude_none=True)["root"], got)
    flat(truth["root"], want)
    assert got == want

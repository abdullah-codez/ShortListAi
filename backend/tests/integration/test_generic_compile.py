"""The generic adapter through Tectonic (M2-T2): both presets compile the canonical sample into
one page that holds all its text."""

import pytest

from shortlist.adapters.generic.presets import preset_style, presets
from shortlist.adapters.generic.render import GenericAdapter
from shortlist.compile.pages import page_count, page_text
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import StyleSpec
from tests import jakes_sample

pytestmark = pytest.mark.integration
ADAPTER = GenericAdapter()


def compile_generic(style: StyleSpec, tectonic: str) -> bytes:
    rendered = ADAPTER.render(jakes_sample.tree(), style)
    return compile_tex(
        rendered.tex,
        tectonic=tectonic,
        timeout_s=300,
        assets={**ADAPTER.assets(style), **SUPPORT_ASSETS},
    ).pdf


@pytest.mark.parametrize("preset_id", sorted(presets()))
def test_a_preset_renders_the_sample_on_one_page(preset_id: str, tectonic_bin: str) -> None:
    pdf = compile_generic(preset_style(preset_id), tectonic_bin)
    text = " ".join(page_text(pdf))
    assert page_count(pdf) == 1
    for word in ("Jake Ryan", "Southwestern University", "Gitlytics"):
        assert word in text

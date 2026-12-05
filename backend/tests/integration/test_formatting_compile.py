"""Studio formatting through Tectonic (--untrusted): ulem, the palette colours and numbered lists
are in the bundle, the formatted text prints, and run links become PDF links."""

import pytest

from shortlist.compile.pages import page_count, page_text
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, StyleSpec
from tests.pdfprobe import link_targets
from tests.unit.test_formatting import ADAPTERS, _style, formatted_tree

pytestmark = pytest.mark.integration
FORBIDDEN = (r"\write18", r"\immediate\write", r"\openin", r"\openout", r"\input")


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_the_formatted_sample_compiles(adapter: str, tectonic_bin: str) -> None:
    style = StyleSpec.model_validate(_style(adapter))
    tex = ADAPTERS[adapter].render(ContentTree.model_validate(formatted_tree()), style).tex
    assert not any(bad in tex for bad in FORBIDDEN)
    pdf = compile_tex(
        tex,
        tectonic=tectonic_bin,
        timeout_s=300,
        assets={**ADAPTERS[adapter].assets(style), **SUPPORT_ASSETS},
    ).pdf
    assert page_count(pdf) == 1
    text = " ".join(page_text(pdf)[0].split())
    assert "Built a REST API with FastAPI used by 40 teams across campus (demo)" in text
    assert "1." in text  # the numbered entry
    links = link_targets(pdf)
    assert "https://fastapi.tiangolo.com" in links
    assert "https://example.com/demo" in links

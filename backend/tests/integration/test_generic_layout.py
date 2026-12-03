"""The generic adapter and the layout map (M2-T2; D-56 asked for this check): the marks change no
pixel and no text of a generic document, and every node with content gets a box."""

from typing import Any

import numpy as np
import pytest

from shortlist.adapters.generic.presets import preset_style, presets
from shortlist.adapters.generic.render import GenericAdapter
from shortlist.compile.layout import build_layout, instrument
from shortlist.compile.pages import glyph_boxes, page_sizes, page_text, render_pages
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree
from shortlist.store.payloads import PageSize
from tests.integration.test_layout_map import document

pytestmark = pytest.mark.integration
ADAPTER = GenericAdapter()
DOCUMENTS = (0, 12)  # raw nodes, wrapped and empty bullets; and two pages


@pytest.fixture(scope="module", params=[(p, n) for p in sorted(presets()) for n in DOCUMENTS])
def compiled(request: pytest.FixtureRequest, tectonic_bin: str) -> dict[str, Any]:
    preset, n = request.param
    data, _ = document(n)
    style = preset_style(preset)
    r = ADAPTER.render(ContentTree.model_validate(data), style)
    assets = {**ADAPTER.assets(style), **SUPPORT_ASSETS}
    plain = compile_tex(r.tex, tectonic=tectonic_bin, timeout_s=300, assets=assets)
    marked = compile_tex(
        instrument(r.tex, r.spans), tectonic=tectonic_bin, timeout_s=300, assets=assets
    )
    pages = [PageSize(w=w, h=h) for w, h in page_sizes(marked.pdf)]
    return {
        "id": request.param, "rendered": r, "plain": plain.pdf, "pdf": marked.pdf,
        "layout": build_layout(marked.aux, pages, 1, glyph_boxes(marked.pdf)),
    }  # fmt: skip


def test_the_marks_change_no_pixel_and_no_text(compiled: dict[str, Any]) -> None:
    ours, plain = render_pages(compiled["pdf"]), render_pages(compiled["plain"])
    assert len(ours) == len(plain)
    for a, b in zip(ours, plain, strict=True):
        assert np.array_equal(a, b), compiled["id"]
    assert page_text(compiled["pdf"]) == page_text(compiled["plain"])


def test_every_node_with_content_has_boxes(compiled: dict[str, Any]) -> None:
    r = compiled["rendered"]
    one_line = {n for n, (a, b) in r.line_map.items() if a == b}
    blocks = set(r.line_map) - one_line
    # raw nodes may print nothing of their own, and a bare entry or section may be empty
    expected = set(r.spans) | {b for b in blocks if b in ("header",)}
    assert expected <= set(compiled["layout"].nodes), compiled["id"]

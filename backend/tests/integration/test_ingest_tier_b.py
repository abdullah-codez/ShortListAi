"""Ingest of a Tier B resume (M2-T7r): the generic replica is built and compiled, and the outcome
says whether the user needs to look. `assess` is pure (no database), so this runs without one."""

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from shortlist.adapters.generic.presets import preset_style
from shortlist.adapters.generic.render import GenericAdapter
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import compile_tex
from shortlist.config import Settings
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.worker import assess
from tests.minipdf import MiniPage, build
from tests.paths import REPO_ROOT

pytestmark = pytest.mark.integration
SYNTH = REPO_ROOT / "corpus" / "replica" / "synthetic"


def render_generic(tree: dict[str, Any], style: StyleSpec, tectonic: str) -> bytes:
    adapter = GenericAdapter()
    return compile_tex(
        adapter.render(ContentTree.model_validate(tree), style).tex, tectonic=tectonic,
        timeout_s=300, assets={**adapter.assets(style), **SUPPORT_ASSETS},
    ).pdf  # fmt: skip


def settings(tectonic: str) -> Settings:
    return Settings(_env_file=None, tectonic_bin=tectonic)


def test_a_generic_pdf_becomes_a_ready_tier_b_replica(tectonic_bin: str) -> None:
    tree = json.loads(Path(SYNTH / "synth-jakes-0-0004.tree.json").read_text(encoding="utf-8"))
    data = render_generic(tree, preset_style("modern_sans"), tectonic_bin)
    out = assess(data, uuid4(), settings(tectonic_bin))
    assert (out.tier, out.status) == ("B", "ready")
    assert out.adapter == "generic"
    assert out.version is not None
    assert out.version.style.adapter == "generic"
    assert out.review is not None
    assert out.review["can_accept"]
    assert out.review["original_pages"] == out.review["replica_pages"] == 1
    assert out.review["missing_lines"] == []
    assert out.originals  # PNGs of the upload for the review screen
    assert out.fonts == []  # Carlito is the original font: no substitution


def test_text_that_cannot_be_placed_goes_to_review_without_a_document(tectonic_bin: str) -> None:
    page = MiniPage()
    for n in range(12):
        page.text(72, 100 + 14 * n, [f"Line {n} of a plain document that is not a resume template"])
    out = assess(build([page]), uuid4(), settings(tectonic_bin))
    assert (out.tier, out.status) == ("B", "needs_review")
    assert out.version is None
    assert out.review is not None
    assert out.review["missing_lines"]
    assert not out.review["can_accept"]


def test_a_swapped_font_asks_the_user_to_look(tectonic_bin: str) -> None:
    """A Helvetica resume maps to Liberation Sans by metric: accepted without a fuss."""
    from tests.unit.test_content import resume_page

    out = assess(build([resume_page()]), uuid4(), settings(tectonic_bin))
    assert out.tier == "B"
    assert out.fonts is not None
    assert [f["match"] for f in out.fonts] == ["metric"]
    assert out.status == "ready"

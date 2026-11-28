"""Every committed synthetic Jake's item is Tier A under the full §2 rules (M1-T10 review)."""

import pytest

from shortlist.rendering import ADAPTERS
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.tiering import tier_of
from tests.paths import REPO_ROOT

pytestmark = pytest.mark.integration
SYNTH = sorted((REPO_ROOT / "corpus" / "replica" / "synthetic").glob("synth-jakes-*.pdf"))


@pytest.mark.parametrize("pdf", SYNTH, ids=[p.stem for p in SYNTH])
def test_synthetic_jakes_is_tier_a(pdf: object) -> None:
    from pathlib import Path

    assert isinstance(pdf, Path)
    result = tier_of(read_pdf(pdf.read_bytes()), [ADAPTERS["jakes"]])
    assert (result.tier, result.reason) == ("A", None)


def test_the_corpus_is_there() -> None:
    assert len(SYNTH) == 20

"""PageModel on real Tectonic output (M1-T6): Jake's canonical sample read back line by line."""

from typing import Any

import pytest

from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.replica.pdfread import Line, PageModel, read_pdf, section_type_for_heading
from tests import jakes_sample

pytestmark = pytest.mark.integration
ADAPTER = JakesAdapter()


def _read(data: dict[str, Any], tectonic: str) -> PageModel:
    style = StyleSpec.model_validate(jakes_sample.style_data())
    tex = ADAPTER.render(ContentTree.model_validate(data), style).tex
    pdf = compile_tex(tex, tectonic=tectonic, timeout_s=300, assets=ADAPTER.assets(style)).pdf
    return read_pdf(pdf)


@pytest.fixture(scope="module")
def canonical(tectonic_bin: str) -> PageModel:
    return _read(jakes_sample.tree_data(), tectonic_bin)


def _line(model: PageModel, starts: str) -> Line:
    return next(line for line in model.pages[0].lines if line.text.startswith(starts))


def test_the_header_reads_back_as_typed(canonical: PageModel) -> None:
    lines = canonical.pages[0].lines
    assert lines[0].text == "Jake Ryan"
    assert lines[0].spans[0].bold
    assert [s.text for s in lines[1].spans if s.text != "|"] == [
        "123-456-7890", "jake@su.edu", "linkedin.com/in/jake", "github.com/jake",
    ]  # fmt: skip
    assert canonical.meta.producer is not None
    assert {link.uri for link in canonical.pages[0].links} >= {"mailto:x@x.com"}


def test_headings_are_small_caps_lines_with_a_rule(canonical: PageModel) -> None:
    heading = _line(canonical, "Experience")
    assert heading.text == "Experience"
    assert "Caps" in heading.spans[0].font
    assert section_type_for_heading(heading.text) == "experience"
    rules = [g for g in canonical.pages[0].graphics if g.x1 - g.x0 > 400]
    assert any(0 < g.top - heading.baseline < 8 for g in rules)  # the rule under the heading


def test_left_and_right_columns_are_separate_spans(canonical: PageModel) -> None:
    line = _line(canonical, "Southwestern University")
    assert [s.text for s in line.spans] == ["Southwestern University", "Georgetown, TX"]
    assert line.spans[0].bold
    assert not line.spans[1].bold
    dates = _line(canonical, "Bachelor of Arts")
    assert dates.spans[-1].text.startswith("Aug. 2018")
    assert all(s.italic for s in dates.spans)


def test_every_word_of_the_sample_is_read_back(canonical: PageModel) -> None:
    text = canonical.text
    for word in ["FastAPI", "PostgreSQL", "Gitlytics", "Simple Paintball", "Languages:"]:
        assert word in text
    assert "  " not in text


def test_f9_one_word_lines_survive(tectonic_bin: str) -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"].append({
        "id": "s9", "kind": "section", "fields": {"type": "custom", "title": "Interests"},
        "children": [
            {"id": "s9.p1", "kind": "paragraph", "runs": [{"text": "Chess"}]},
            {"id": "s9.p2", "kind": "paragraph", "runs": [{"text": "Go"}]},
        ],
    })  # fmt: skip
    texts = [line.text for line in _read(data, tectonic_bin).pages[0].lines]
    assert texts[-3:] == ["Interests", "Chess", "Go"]


def test_ligatures_read_back_as_letters(tectonic_bin: str) -> None:
    """Review B2: "office" must not come back as o + U+FB03 + ce (the absent-term check and the
    text round trip compare letters)."""
    data = jakes_sample.tree_data()
    words = "Ran office fluffy flight Airflow workflows efficiently"
    data["root"]["children"][2]["children"][0]["children"][0]["runs"] = [{"text": words}]
    text = _read(data, tectonic_bin).text
    assert words in text
    assert not any(0xFB00 <= ord(ch) <= 0xFB06 for ch in text)

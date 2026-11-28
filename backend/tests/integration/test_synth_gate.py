"""Synthetic Jake's corpus (M1-T9) and the Gate M1 measures on it.

Each generated item is compiled, read back with the PageModel and extracted: the tree must
equal the ground truth (identity fields included), and the code-pane round trip must be
stable. Also: the extractor refuses shapes it can't read exactly (NotJakes), and keeps links
inside bullets.
"""

import copy
import shutil
import uuid
from typing import Any

import pytest
from evals import synth

from shortlist.adapters.jakes.extract import NotJakes, _is_smallcaps
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, DocumentVersion, StyleSpec
from shortlist.replica.pdfread import read_pdf
from tests import jakes_sample
from tests.integration.test_jakes_extract import _norm

pytestmark = pytest.mark.integration
ADAPTER = JakesAdapter()
ITEMS = 12
IDENTITY = ("name", "title", "org", "dates", "location", "text", "url")


def _identity(node: dict[str, Any]) -> list[tuple[str, str, str]]:
    out = [(node["id"], k, v) for k, v in sorted(node.get("fields", {}).items()) if k in IDENTITY]
    for child in node.get("children", []):
        out += _identity(child)
    return out


@pytest.fixture(scope="module", params=range(ITEMS))
def item(request: pytest.FixtureRequest, tectonic_bin: str) -> synth.Generated:
    return synth.generate_item("jakes", 0, request.param, tectonic=tectonic_bin)


def test_items_fit_tier_a(item: synth.Generated) -> None:
    assert 1 <= item.pages <= synth.MAX_PAGES
    assert ADAPTER.fingerprint(read_pdf(item.pdf)) >= 0.8


def test_extraction_recovers_the_ground_truth(item: synth.Generated) -> None:
    """Gate M1 `identity_roundtrip` (and the whole tree)."""
    tree, _ = ADAPTER.extract(read_pdf(item.pdf))
    got = tree.model_dump(mode="json", exclude_none=True)["root"]
    truth = ContentTree.model_validate(item.tree).model_dump(mode="json", exclude_none=True)["root"]
    assert _identity(got) == _identity(truth)
    assert _norm(got) == _norm(truth)


def test_the_code_pane_round_trip_is_stable(item: synth.Generated) -> None:
    """Gate M1 `code_stable`: render(parse(render(doc))) == render(doc)."""
    version = DocumentVersion(
        document_id=uuid.uuid4(), resume_id=uuid.uuid4(), kind="base", version=0,
        parent_version=None, tree=ContentTree.model_validate(item.tree),
        style=StyleSpec.model_validate(item.style), created_by="ingest",
    )  # fmt: skip
    tex = ADAPTER.render(version.tree, version.style).tex
    result = ADAPTER.parse(tex + "\n", version)
    assert ADAPTER.render(result.tree, result.style).tex == tex


def test_items_are_the_same_for_the_same_seed() -> None:
    a, b = synth.item_rng(0, 3), synth.item_rng(0, 3)
    assert synth.tree(a) == synth.tree(b)
    assert synth.style(a) == synth.style(b)


# ------------------------------------------------------------------ refusals and links


def _compile(data: dict[str, Any], style: dict[str, Any], tectonic: str) -> Any:
    s = StyleSpec.model_validate(style)
    tex = ADAPTER.render(ContentTree.model_validate(data), s).tex
    return read_pdf(
        compile_tex(tex, tectonic=tectonic, timeout_s=300, assets=ADAPTER.assets(s)).pdf
    )


def test_section_level_bullets_are_refused(tectonic_bin: str) -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"].append({
        "id": "s9", "kind": "section",
        "fields": {"type": "certifications", "title": "Certifications"},
        "children": [{"id": "s9.b1", "kind": "bullet", "runs": [{"text": "Cloud Practitioner"}]}],
    })  # fmt: skip
    with pytest.raises(NotJakes):
        ADAPTER.extract(_compile(data, jakes_sample.style_data(), tectonic_bin))


def test_bullets_without_a_glyph_are_refused(tectonic_bin: str) -> None:
    style = copy.deepcopy(jakes_sample.style_data())
    style["bullets"] = {"glyph": "none"}
    with pytest.raises(NotJakes):
        ADAPTER.extract(_compile(jakes_sample.tree_data(), style, tectonic_bin))


def test_a_link_inside_a_bullet_keeps_its_url(tectonic_bin: str) -> None:
    """Review B2."""
    data = jakes_sample.tree_data()
    bullet = data["root"]["children"][2]["children"][0]["children"][0]
    bullet["runs"] = [{"text": "Wrote the "}, {"text": "docs", "url": "https://example.com/docs"},
                      {"text": " for the API"}]  # fmt: skip
    tree, _ = ADAPTER.extract(_compile(data, jakes_sample.style_data(), tectonic_bin))
    runs = tree.root.children[2].children[0].children[0].runs
    assert [(r.text.strip(), r.url) for r in runs if r.url] == [
        ("docs", "https://example.com/docs")
    ]
    assert "".join(r.text for r in runs) == "Wrote the docs for the API"


def test_company_first_rows_are_recovered(tectonic_bin: str) -> None:
    """Review H2: rows are read by what their right side holds."""
    style = copy.deepcopy(jakes_sample.style_data())
    from shortlist.adapters.jakes.params import JakesParams

    defaults = JakesParams().model_dump(mode="json")["entry_rows"]
    style["adapter_params"] = {"entry_rows": {**defaults, "experience": [
        {"left": {"fields": ["org"]}, "right": {"fields": ["location"]}},
        {"left": {"fields": ["title"]}, "right": {"fields": ["dates"]}},
    ]}}  # fmt: skip
    data = jakes_sample.tree_data()
    tree, got_style = ADAPTER.extract(_compile(data, style, tectonic_bin))
    entry = tree.root.children[2].children[0]
    truth = data["root"]["children"][2]["children"][0]["fields"]
    assert {k: entry.fields[k] for k in truth} == truth
    rows = got_style.adapter_params["entry_rows"]["experience"]  # type: ignore[index]
    assert [r["left"]["fields"] for r in rows] == [["org"], ["title"]]  # type: ignore[index]


@pytest.mark.parametrize(
    ("font", "smallcaps"),
    [("LMRomanCaps10-Regular", True), ("CMCSC10", True), ("Lato-SC", True), ("CMR10", False)],
)
def test_small_caps_fonts_are_recognised_by_name(font: str, smallcaps: bool) -> None:
    """Review H1: pdfLaTeX Jake's PDFs use CMCSC10."""
    assert _is_smallcaps(font) is smallcaps


def test_the_generator_writes_files_and_manifest(tmp_path: Any, tectonic_bin: str) -> None:
    corpus = tmp_path / "corpus"
    (corpus / "replica").mkdir(parents=True)
    (corpus / "replica" / "manifest.yaml").write_text("items: []\n", encoding="utf-8")
    items = [synth.generate_item("jakes", 5, i, tectonic=tectonic_bin) for i in range(2)]
    synth.write(items, corpus, "jakes", 5)
    synth.write(items, corpus, "jakes", 5)  # idempotent: replaces, doesn't duplicate
    from evals.corpus import load_manifest

    manifest = load_manifest(corpus / "replica" / "manifest.yaml")
    assert [i.id for i in manifest.items] == ["synth-jakes-5-0000", "synth-jakes-5-0001"]
    assert all(i.origin == "synthetic" for i in manifest.items)
    for i in items:
        assert (corpus / synth.SYNTH_DIR / f"{i.id}.pdf").read_bytes().startswith(b"%PDF")
        assert (corpus / synth.SYNTH_DIR / f"{i.id}.tree.json").is_file()
    assert shutil.which("tectonic") or tectonic_bin

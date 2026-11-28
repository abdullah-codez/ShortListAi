"""Jake's extract + fingerprint (M1-T7) on synthetic Jake's PDFs.

ROADMAP done-when: on synthetic Jake's PDFs, the tree equals the ground truth and the style is
within tolerance. Raw nodes can't be recovered from a PDF (they are hand-written LaTeX), so
documents with raw nodes aren't part of this gate.
"""

import copy
from typing import Any

import pytest

from shortlist.adapters.jakes.extract import NotJakes
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.replica.pdfread import read_pdf
from tests import jakes_sample
from tests.integration.test_layout_map import document
from tests.minipdf import MiniPage, build

pytestmark = pytest.mark.integration
ADAPTER = JakesAdapter()
RAW_DOCS = {4, 10, 16}  # documents of the layout gate that hold raw nodes
MARGIN_TOLERANCE = 2.0  # pt; calibration (M2) refines the rest
SIZE_TOLERANCE = 0.3  # pt (D-53: base size within 0.25 bp of a class size)


def _extra(n: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Style variants the layout gate doesn't cover."""
    data, style = jakes_sample.tree_data(), copy.deepcopy(jakes_sample.style_data())
    changes: list[dict[str, Any]] = [
        {"links": {"style": "colored"},
         "colors": {"text": "#222222", "heading": "#003366", "rule": "#003366", "link": "#0055aa"}},
        {"skills": {"label_bold": False, "label_suffix": " -", "separator": " | "}},
        {"bullets": {"glyph": chr(0x25AA)}, "header": {"contact_separator": " / ",
                                                        "name_bold": False}},
        {"heading": {"case": "upper", "bold": True, "rule": "above", "rule_weight_pt": 1.0}},
    ]  # fmt: skip
    for key, value in changes[n].items():
        style[key] = {**style.get(key, {}), **value}
    return data, style


CASES = [("gate", n) for n in range(20) if n not in RAW_DOCS] + [("extra", n) for n in range(4)]


def _norm(node: dict[str, Any]) -> Any:
    """A node's content without ids: kind, fields, items, run text and styled runs, children."""
    out: dict[str, Any] = {"kind": node["kind"]}
    if node.get("fields"):
        out["fields"] = dict(sorted(node["fields"].items()))
    if node.get("items"):
        out["items"] = node["items"]
    if node.get("runs"):
        out["text"] = " ".join("".join(r["text"] for r in node["runs"]).split())
        out["styled"] = [
            (" ".join(r["text"].split()), bool(r.get("bold")), bool(r.get("italic")),
             r.get("url"))
            for r in node["runs"] if r.get("bold") or r.get("italic") or r.get("url")
        ]  # fmt: skip
    if node.get("children"):
        out["children"] = [_norm(c) for c in node["children"] if not c.get("hidden")]
    return out


@pytest.fixture(scope="module", params=CASES, ids=lambda c: f"{c[0]}-{c[1]}")
def extracted(request: pytest.FixtureRequest, tectonic_bin: str) -> dict[str, Any]:
    kind, n = request.param
    data, style_data = document(n) if kind == "gate" else _extra(n)
    tree, style = ContentTree.model_validate(data), StyleSpec.model_validate(style_data)
    tex = ADAPTER.render(tree, style).tex
    pdf = compile_tex(tex, tectonic=tectonic_bin, timeout_s=300, assets=ADAPTER.assets(style)).pdf
    model = read_pdf(pdf)
    got_tree, got_style = ADAPTER.extract(model)
    return {
        "case": request.param, "tree": tree, "style": style, "model": model,
        "got_tree": got_tree, "got_style": got_style,
    }  # fmt: skip


def test_jakes_pdfs_fingerprint_as_jakes(extracted: dict[str, Any]) -> None:
    assert ADAPTER.fingerprint(extracted["model"]) >= 0.8, extracted["case"]


def test_the_tree_equals_the_ground_truth(extracted: dict[str, Any]) -> None:
    truth = _norm(extracted["tree"].model_dump(mode="json", exclude_none=True)["root"])
    got = _norm(extracted["got_tree"].model_dump(mode="json", exclude_none=True)["root"])
    assert got == truth, extracted["case"]


def test_the_style_is_within_tolerance(extracted: dict[str, Any]) -> None:
    truth = extracted["style"].model_dump(mode="json")
    got = extracted["got_style"].model_dump(mode="json")
    case = extracted["case"]
    assert got["page"]["size"] == truth["page"]["size"], case
    for side, value in truth["page"]["margins_pt"].items():
        assert abs(got["page"]["margins_pt"][side] - value) <= MARGIN_TOLERANCE, (case, side)
    for role in ("body", "heading", "name"):
        assert got["fonts"][role]["family"] == truth["fonts"][role]["family"], (case, role)
    for key in ("base_size_pt", "name_size_pt", "heading_size_pt"):
        assert abs(got["fonts"][key] - truth["fonts"][key]) <= SIZE_TOLERANCE, (case, key)
    for group in ("header", "bullets", "skills", "links", "colors"):
        expected = {k: v for k, v in truth[group].items() if k in _MEASURED[group]}
        assert {k: got[group][k] for k in expected} == expected, (case, group)
    heading = {k: truth["heading"][k] for k in ("case", "bold", "rule")}
    assert {k: got["heading"][k] for k in heading} == heading, case
    if truth["heading"]["rule"] != "none":
        assert abs(got["heading"]["rule_weight_pt"] - truth["heading"]["rule_weight_pt"]) <= 0.1


# StyleSpec fields the extractor measures (the rest keep their defaults until calibration, M2).
_MEASURED = {
    "header": {"align", "name_bold", "name_smallcaps", "contact_separator", "contact_lines"},
    "bullets": {"glyph"},
    "skills": {"label_bold", "label_suffix", "separator"},
    "links": {"style"},
    "colors": {"text", "heading", "link"},
}


def test_a_pdf_from_another_template_scores_low_and_is_refused() -> None:
    page = MiniPage().text(72, 100, ["Alex Example"], font="F2", size=18)
    for k, line in enumerate(["Engineer at Examplecorp", "Built things", "Shipped more things"]):
        page.text(72, 130 + 14 * k, [line])
    model = read_pdf(build([page]))
    assert ADAPTER.fingerprint(model) < 0.5
    with pytest.raises(NotJakes):
        ADAPTER.extract(model)

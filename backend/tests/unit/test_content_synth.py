"""The generic extractor against the 20 committed synthetic items, which carry exact ground
truth (M2-T3): every text field, bullet, skills row and entry field comes back as written, and
the coverage gate passes. (Gate M2: `text_roundtrip = 1.0`.)"""

import json
from pathlib import Path
from typing import Any

import pytest

from shortlist.replica.content import extract_content
from shortlist.replica.pdfread import read_pdf
from tests.paths import REPO_ROOT

SYNTH = sorted((REPO_ROOT / "corpus" / "replica" / "synthetic").glob("synth-jakes-*.pdf"))


def flat(node: dict[str, Any], out: list[tuple[str, ...]]) -> None:
    kind = node["kind"]
    if kind == "header":
        out.append(("name", node["fields"]["name"]))
        out += [("contact", c["fields"]["text"]) for c in node.get("children", [])]
    elif kind == "section":
        out.append(("section", node["fields"]["type"], node["fields"]["title"]))
    elif kind == "entry":
        out += [("entry." + k, v) for k, v in sorted(node.get("fields", {}).items())]
        out.append(("items", ", ".join(node.get("items", []))))
    elif kind in ("bullet", "paragraph"):
        out.append((kind, "".join(r["text"] for r in node.get("runs", [])).strip()))
    elif kind == "skills_row":
        label = node.get("fields", {}).get("label", "")
        out.append(("skills", label, ", ".join(node.get("items", []))))
    for child in node.get("children", []):
        flat(child, out)


@pytest.mark.parametrize("pdf", SYNTH, ids=[p.stem for p in SYNTH])
def test_the_extracted_tree_matches_the_ground_truth(pdf: Path) -> None:
    truth = json.loads(pdf.with_suffix(".tree.json").read_text(encoding="utf-8"))
    result = extract_content(read_pdf(pdf.read_bytes()))
    assert result.tree is not None
    assert result.report.ok, result.report.problems
    got: list[tuple[str, ...]] = []
    want: list[tuple[str, ...]] = []
    flat(result.tree.model_dump(mode="json", exclude_none=True)["root"], got)
    flat(truth["root"], want)
    assert got == want


def test_the_corpus_is_there() -> None:
    assert len(SYNTH) == 20

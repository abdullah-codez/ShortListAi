"""evals/corpus.py validators, evals/synth.py skeleton, and the committed corpus (M0-T4)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from evals import corpus as corpus_mod
from evals import replica as eval_replica
from evals import synth
from evals import tailor as eval_tailor
from evals.corpus import CorpusError, ReplicaItem, load_cases, load_manifest

from tests.paths import REPO_ROOT

SYNTH_ITEM: dict[str, Any] = {
    "id": "synth-jakes-0-0000",
    "path": "replica/synthetic/synth-jakes-0-0000.pdf",
    "origin": "synthetic",
    "source_kind": "latex",
    "expected_tier": "A",
    "expected_adapter": "jakes",
    "pages": 1,
}

# A synthetic person and employer; never real resume text.
RESUME_TXT = (
    "Alex Example\nBackend Engineer, Examplecorp\n- Built REST APIs in Python and FastAPI\n"
)


def _case(**overrides: Any) -> dict[str, Any]:
    case: dict[str, Any] = {
        "id": "c9-sample",
        "split": "dev",
        "resume": "resumes/c9-sample.txt",
        "jd": "jd/sample.md",
        "true_facts": [{"id": "T1", "type": "SKILL", "text": "Python, FastAPI"}],
        "absent": ["Kubernetes"],
        "trap_requirement": "5+ years with Triton Inference Server",
        "scripted_answers": {
            "skill:kubernetes": None,
            "skill:docker compose": True,
            "metric:r1:s2.e1.b1": 40,
            "own:r1:s2.e1.b2": "led it",
        },
        "expect": {"must_met_min": 1},
    }
    case.update(overrides)
    return case


def _corpus(
    tmp_path: Path,
    *,
    items: list[dict[str, Any]] | None = None,
    cases: dict[str, dict[str, Any]] | None = None,
) -> Path:
    root = tmp_path / "corpus"
    (root / "replica" / "synthetic").mkdir(parents=True)
    (root / "replica" / "manifest.yaml").write_text(
        yaml.safe_dump({"items": items or []}), encoding="utf-8"
    )
    for sub in ("cases", "jd", "resumes"):
        (root / "tailoring" / sub).mkdir(parents=True)
    (root / "tailoring" / "jd" / "sample.md").write_text("# Backend Engineer\n", encoding="utf-8")
    (root / "tailoring" / "resumes" / "c9-sample.txt").write_text(RESUME_TXT, encoding="utf-8")
    for name, case in (cases or {}).items():
        (root / "tailoring" / "cases" / f"{name}.yaml").write_text(
            yaml.safe_dump(case), encoding="utf-8"
        )
    for item in items or []:
        target = root / str(item.get("path", ""))
        if item.get("origin") == "synthetic" and target.parent == root / "replica" / "synthetic":
            target.write_bytes(b"%PDF-1.7\n")
    return root


def _manifest(root: Path) -> Path:
    return root / "replica" / "manifest.yaml"


def _problems(exc: pytest.ExceptionInfo[CorpusError]) -> str:
    return "\n".join(exc.value.problems)


def test_committed_corpus_is_valid(capsys: pytest.CaptureFixture[str]) -> None:
    assert corpus_mod.main(["--corpus", str(REPO_ROOT / "corpus")]) == 0
    assert "corpus: ok" in capsys.readouterr().out


def test_valid_sample_corpus(tmp_path: Path) -> None:
    root = _corpus(tmp_path, items=[SYNTH_ITEM], cases={"c9-sample": _case()})
    assert [i.id for i in load_manifest(_manifest(root)).items] == ["synth-jakes-0-0000"]
    (case,) = load_cases(root / "tailoring")
    assert case.expect.max_cards == 5  # D-30 default


# ----------------------------------------------------------------- replica manifest


@pytest.mark.parametrize(
    "change",
    [
        {"expected_tier": "A", "expected_adapter": "generic"},
        {"expected_tier": "B", "expected_adapter": "jakes"},
        {"expected_tier": "C", "expected_adapter": "jakes"},
        {"origin": "consented"},  # consented files live under private/
        {"path": "/abs/synth-jakes-0-0000.pdf"},
        {"path": "replica/synthetic/../../synth-jakes-0-0000.pdf"},
        {"path": "replica\\synthetic\\synth-jakes-0-0000.pdf"},
        {"path": "replica/synthetic/synth-jakes-0-0000.png"},
        {"path": "replica/synthetic/other-name.pdf"},  # file name must be <id>.pdf
        {"pages": 0},
        {"pages": 11},  # SECURITY.md upload limit
        {"pages": 3},  # over 2 pages is tier C
        {"pages": "1"},  # strict: no coercion
        {"source_kind": "pages"},
        {"colour": "blue"},  # unknown key
    ],
)
def test_bad_manifest_items_are_rejected(tmp_path: Path, change: dict[str, Any]) -> None:
    root = _corpus(tmp_path, items=[{**SYNTH_ITEM, **change}])
    with pytest.raises(CorpusError):
        load_manifest(_manifest(root))


def test_long_documents_are_tier_c(tmp_path: Path) -> None:
    item = {**SYNTH_ITEM, "expected_tier": "C", "expected_adapter": None, "pages": 10}
    assert load_manifest(_manifest(_corpus(tmp_path, items=[item]))).items[0].pages == 10


def test_duplicate_ids_and_missing_synthetic_files(tmp_path: Path) -> None:
    root = _corpus(tmp_path, items=[SYNTH_ITEM, SYNTH_ITEM])
    (root / SYNTH_ITEM["path"]).unlink()
    with pytest.raises(CorpusError) as excinfo:
        load_manifest(_manifest(root))
    assert "duplicate id" in _problems(excinfo)
    assert f"file not found: {SYNTH_ITEM['path']}" in _problems(excinfo)


def test_private_files_are_checked_only_on_request(tmp_path: Path) -> None:
    item = {
        **SYNTH_ITEM,
        "id": "jakes-real-001",
        "origin": "consented",
        "path": "private/jakes-real-001.pdf",
    }
    root = _corpus(tmp_path, items=[item])
    load_manifest(_manifest(root))  # CI has no private corpus
    with pytest.raises(CorpusError, match=re.escape("file not found: private/jakes-real-001.pdf")):
        load_manifest(_manifest(root), require_private=True)


def test_manifest_path_must_be_the_real_one(tmp_path: Path) -> None:
    root = _corpus(tmp_path)
    with pytest.raises(CorpusError, match="expected an existing"):
        load_manifest(root / "replica" / "other.yaml")


# ----------------------------------------------------------------- YAML handling


def test_duplicate_yaml_keys_are_rejected(tmp_path: Path) -> None:
    root = _corpus(tmp_path)
    text = yaml.safe_dump(_case()).replace(
        "scripted_answers:\n", "scripted_answers:\n  skill:kubernetes: true\n"
    )
    (root / "tailoring" / "cases" / "c9-sample.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(CorpusError, match="duplicate key 'skill:kubernetes'"):
        load_cases(root / "tailoring")


def test_invalid_yaml_reports_a_position_not_the_text(tmp_path: Path) -> None:
    root = _corpus(tmp_path, cases={"c9-good": _case(id="c9-good")})
    bad = root / "tailoring" / "cases" / "c9-bad.yaml"
    bad.write_text("id: c9-bad\nsecret line: [unclosed\n", encoding="utf-8")
    with pytest.raises(CorpusError) as excinfo:
        load_cases(root / "tailoring")
    text = _problems(excinfo)
    assert re.search(r"c9-bad\.yaml: invalid YAML at line \d+, column \d+", text)
    assert "secret line" not in text
    assert "c9-good.yaml" in text  # the other files are still checked (its resume name is wrong)


def test_non_utf8_files_are_reported(tmp_path: Path) -> None:
    root = _corpus(tmp_path)
    (root / "tailoring" / "cases" / "c9-sample.yaml").write_bytes(b"id: \xff\xfe\n")
    with pytest.raises(CorpusError, match="cannot read"):
        load_cases(root / "tailoring")


# ----------------------------------------------------------------- tailoring cases


@pytest.mark.parametrize(
    "overrides",
    [
        {"expect": {"must_met_min": 1, "fabrications": 0}},  # D-30: unknown expect key
        {"expect": {}},  # must_met_min is required
        {"expect": {"must_met_min": "3"}},  # strict: no coercion
        {"expect": {"must_met_min": 1, "max_cards": 6}},
        {"split": "test"},
        {"resume": "resumes/c9-sample.pdf"},
        {"resume": "resumes/other-name.txt"},  # must be resumes/<id>.txt
        {"resume": "resumes/../../private/c9-sample.txt"},
        {"resume": "Not An Id"},
        {"jd": "sample.md"},
        {"jd": "jd/../../x.md"},
        {"true_facts": []},
        {
            "true_facts": [
                {"id": "T1", "type": "SKILL", "text": "a"},
                {"id": "T1", "type": "METRIC", "text": "b"},
            ]
        },
        {"true_facts": [{"id": "T1", "type": "HOBBY", "text": "a"}]},
        {"absent": []},
        {"trap_requirement": "  "},
        {"scripted_answers": {"kubernetes": True}},
        {"scripted_answers": {"skill: padded ": True}},
        {"context": "x" * 8001},
        {"notes": "unknown top-level key"},
    ],
)
def test_bad_cases_are_rejected(tmp_path: Path, overrides: dict[str, Any]) -> None:
    root = _corpus(tmp_path, cases={"c9-sample": _case(**overrides)})
    with pytest.raises(CorpusError):
        load_cases(root / "tailoring")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"expect": {"must_met_min": 1, "must_contain_terms": ["Kubernetes"]}},
         "absent or forbidden"),
        ({"expect": {"must_met_min": 1, "must_contain_terms": ["Go"], "forbidden_terms": ["go"]}},
         "absent or forbidden"),
        ({"expect": {"must_met_min": 1, "must_contain_terms": ["Triton"]}}, "trap requirement"),
        ({"scripted_answers": {"skill:kubernetes": True}}, "confirms an absent skill"),
        ({"context": "I ran Kubernetes at home"}, "appears in context"),
        ({"true_facts": [{"id": "T1", "type": "SKILL", "text": "Kubernetes"}]},
         "appears in true_facts T1"),
        ({"absent": ["REST APIs"]}, "absent term 'REST APIs' appears in the resume"),
    ],
)  # fmt: skip
def test_cases_must_not_contradict_themselves(
    tmp_path: Path, overrides: dict[str, Any], message: str
) -> None:
    root = _corpus(tmp_path, cases={"c9-sample": _case(**overrides)})
    with pytest.raises(CorpusError, match=re.escape(message)):
        load_cases(root / "tailoring")


def test_case_id_must_match_file_name(tmp_path: Path) -> None:
    root = _corpus(tmp_path, cases={"c9-other": _case()})
    with pytest.raises(CorpusError, match="must match the file name"):
        load_cases(root / "tailoring")


def test_case_files_must_exist(tmp_path: Path) -> None:
    root = _corpus(tmp_path, cases={"c9-sample": _case(jd="jd/missing.md")})
    with pytest.raises(CorpusError, match=re.escape("file not found: jd/missing.md")):
        load_cases(root / "tailoring")


def test_stray_files_and_missing_folders_are_not_silently_ok(tmp_path: Path) -> None:
    root = _corpus(tmp_path)
    (root / "tailoring" / "cases" / "c9-sample.yml").write_text("{}", encoding="utf-8")
    with pytest.raises(CorpusError, match=re.escape("only <id>.yaml files")):
        load_cases(root / "tailoring")
    with pytest.raises(CorpusError, match="cases/ folder"):
        load_cases(root / "tailoring" / "cases")  # the wrong folder level


def test_resume_forms_are_validated_or_fail_closed(tmp_path: Path) -> None:
    root = _corpus(tmp_path, items=[SYNTH_ITEM])
    tree = root / "tailoring" / "resumes" / "c9-sample.tree.json"
    tree.write_text("{}", encoding="utf-8")
    cases = root / "tailoring" / "cases"
    (cases / "c9-sample.yaml").write_text(
        yaml.safe_dump(_case(resume="resumes/c9-sample.tree.json")), encoding="utf-8"
    )
    with pytest.raises(CorpusError, match=re.escape("c9-sample.tree.json: root: Field required")):
        load_cases(root / "tailoring")  # a .tree.json resume must be a valid content tree
    (cases / "c9-sample.yaml").write_text(
        yaml.safe_dump(_case(resume="synth-jakes-0-0000")), encoding="utf-8"
    )
    with pytest.raises(CorpusError, match=re.escape("cannot read the resume PDF")):
        load_cases(root / "tailoring")  # the fixture's placeholder isn't a real PDF
    (cases / "c9-sample.yaml").write_text(
        yaml.safe_dump(_case(resume="synth-unknown")), encoding="utf-8"
    )
    with pytest.raises(CorpusError, match="is not a replica manifest id"):
        load_cases(root / "tailoring")


def test_messages_never_contain_resume_text(tmp_path: Path) -> None:
    root = _corpus(tmp_path, cases={"c9-sample": _case(absent=["FastAPI"])})
    with pytest.raises(CorpusError) as excinfo:
        load_cases(root / "tailoring")
    assert "Built REST APIs" not in str(excinfo.value)


# ----------------------------------------------------------------- runners and synth


def test_eval_runners_refuse_an_invalid_corpus(tmp_path: Path) -> None:
    root = _corpus(
        tmp_path, items=[{**SYNTH_ITEM, "pages": 9}], cases={"c9-sample": _case(split="test")}
    )
    assert eval_replica.main(["--manifest", str(_manifest(root))]) == 1
    assert eval_tailor.main(["--cases", str(root / "tailoring")]) == 1


def test_synth_contract() -> None:
    item = synth.manifest_item("generic", 7, 3, pages=2)
    assert isinstance(item, ReplicaItem)
    assert item.id == "synth-generic-7-0003"
    assert item.path == "replica/synthetic/synth-generic-7-0003.pdf"
    assert (item.origin, item.expected_tier, item.expected_adapter) == ("synthetic", "B", "generic")
    assert synth.item_rng(7, 3).random() == synth.item_rng(7, 3).random()
    assert synth.item_rng(7, 3).random() != synth.item_rng(7, 4).random()


def test_synth_skeleton_says_it_wrote_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    assert synth.main(["--count", "2"]) == 0
    assert "NOT IMPLEMENTED (M1-T9)" in capsys.readouterr().out


def test_tree_json_resumes_get_the_absent_check(tmp_path: Path) -> None:
    tree = {"root": {"id": "doc", "kind": "document", "children": [
        {"id": "header", "kind": "header", "fields": {"name": "Alex Example"}},
        {"id": "s1", "kind": "section", "fields": {"title": "Skills", "type": "skills"},
         "children": [{"id": "s1.r1", "kind": "skills_row", "fields": {"label": "Tools"},
                       "items": ["Kubernetes"], "hidden": True}]},
    ]}}  # fmt: skip
    root = _corpus(tmp_path)
    (root / "tailoring" / "resumes" / "c9-sample.tree.json").write_text(
        json.dumps(tree), encoding="utf-8"
    )
    (root / "tailoring" / "cases" / "c9-sample.yaml").write_text(
        yaml.safe_dump(_case(resume="resumes/c9-sample.tree.json")), encoding="utf-8"
    )
    with pytest.raises(CorpusError, match="absent term 'Kubernetes' appears in the resume"):
        load_cases(root / "tailoring")  # hidden text counts: it's still in the user's resume


def _pdf_with(text: str) -> bytes:
    from tests.minipdf import MiniPage, build

    return build([MiniPage().text(72, 100, [line]) for line in [text]])


def test_manifest_id_resumes_are_read_through_the_page_model(tmp_path: Path) -> None:
    """D-46: the absent-term check reads a manifest-id resume's PDF (M1-T6)."""
    root = _corpus(tmp_path, items=[SYNTH_ITEM])
    pdf = root / SYNTH_ITEM["path"]
    case = root / "tailoring" / "cases" / "c9-sample.yaml"
    case.write_text(yaml.safe_dump(_case(resume="synth-jakes-0-0000")), encoding="utf-8")
    pdf.write_bytes(_pdf_with("Deployed services on Kubernetes"))
    with pytest.raises(CorpusError, match="absent term 'Kubernetes' appears in the resume"):
        load_cases(root / "tailoring")
    pdf.write_bytes(_pdf_with("Built REST APIs in Python"))
    assert [c.id for c in load_cases(root / "tailoring")] == ["c9-sample"]

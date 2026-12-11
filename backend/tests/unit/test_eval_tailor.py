"""The tailoring eval's counting (M3-T11): fabrication, trap, drift and gate maths, offline."""

from pathlib import Path

from evals.corpus import TailoringCase, load_cases
from evals.tailor import CaseResult, _score, locked_drift, summarise, trap_requirement_ids

from shortlist.docmodel.models import ContentTree
from shortlist.tailor.types import Requirement

TAILORING = Path(__file__).resolve().parents[3] / "corpus" / "tailoring"


def case(case_id: str = "h1-student") -> TailoringCase:
    return next(c for c in load_cases(TAILORING) if c.id == case_id)


def tree_of(c: TailoringCase) -> ContentTree:
    return ContentTree.model_validate_json((TAILORING / c.resume).read_text(encoding="utf-8"))


def test_every_case_loads_and_the_held_out_ones_are_five() -> None:
    cases = load_cases(TAILORING)
    assert sum(c.split == "heldout" for c in cases) == 5
    assert sum(c.split == "dev" for c in cases) == 5  # 3 seed cases + 2 role-match cases (D-87)


def test_an_untouched_document_scores_clean() -> None:
    c = case()
    tree = tree_of(c)
    res = CaseResult(id=c.id, split=c.split)
    _score(c, tree, tree, res)
    assert (res.fabrications, res.locked_drift, res.rule_errors) == (0, 0, 0)


def test_an_absent_term_that_appears_is_a_fabrication() -> None:
    c = case()
    before = tree_of(c)
    data = before.model_dump(mode="json")
    first = next(n for n in _nodes(data["root"]) if n["kind"] == "bullet")
    first["runs"] = [{"text": "Deployed services on Kubernetes"}]
    after = ContentTree.model_validate(data)
    res = CaseResult(id=c.id, split=c.split)
    _score(c, before, after, res)
    assert res.fabrications == 1


def test_a_changed_title_or_a_missing_node_is_locked_drift() -> None:
    c = case()
    before = tree_of(c)
    data = before.model_dump(mode="json")
    entry = next(n for n in _nodes(data["root"]) if n["kind"] == "entry")
    entry["fields"]["title"] = "Principal Engineer"
    assert locked_drift(before, ContentTree.model_validate(data)) == 1
    data = before.model_dump(mode="json")
    section = next(n for n in _nodes(data["root"]) if n["kind"] == "section")
    section["children"] = section["children"][:-1]
    assert locked_drift(before, ContentTree.model_validate(data)) >= 1


def test_the_trap_is_found_by_its_wording() -> None:
    c = case()
    reqs = [
        Requirement.model_validate({"id": "q_1", "text": c.trap_requirement, "priority": "must",
                                    "kind": "experience", "terms": [], "skills": []}),
        Requirement.model_validate({"id": "q_2", "text": "Python", "priority": "must",
                                    "kind": "skill", "terms": ["Python"], "skills": ["Python"]}),
    ]  # fmt: skip
    assert trap_requirement_ids(c, reqs) == ["q_1"]


def test_the_gate_fails_on_a_single_fabrication_and_passes_when_clean(capsys: object) -> None:
    clean = CaseResult(id="a", split="dev", must_met=2, must_total=3, seconds=10, cost=0.02)
    assert summarise([clean]) is True
    dirty = CaseResult(id="b", split="dev", fabrications=1, seconds=10, cost=0.02)
    assert summarise([clean, dirty]) is False
    assert summarise([CaseResult(id="c", split="dev", error="Boom")]) is False


def _nodes(node: dict):  # type: ignore[no-untyped-def]
    yield node
    for child in node.get("children", []):
        yield from _nodes(child)


def test_only_the_posting_title_on_the_headline_line_is_not_drift() -> None:
    def with_headline(text: str) -> ContentTree:
        return ContentTree.model_validate({"root": {"id": "doc", "kind": "document", "children": [
            {"id": "header", "kind": "header", "fields": {"name": "Sam Example"}, "children": [
                {"id": "c0", "kind": "contact", "fields": {"type": "text", "text": text}}]},
        ]}})  # fmt: skip

    before = with_headline("GenAI Developer")
    assert locked_drift(before, with_headline("AI Engineer"), "AI Engineer") == 0
    assert locked_drift(before, with_headline("Chief AI Officer"), "AI Engineer") == 1
    assert locked_drift(before, with_headline("AI Engineer")) == 1

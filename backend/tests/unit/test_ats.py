"""The ATS match score (tailor/ats.py, D-85). Synthetic people and companies only."""

from typing import Any

from shortlist.docmodel.models import ContentTree
from shortlist.tailor.ats import ats_score, keyword_hits
from shortlist.tailor.types import Requirement


def req(
    n: int, terms: list[str], priority: str = "must", skills: list[str] | None = None
) -> Requirement:
    return Requirement(
        id=f"q_{n}", text=" / ".join(terms) or "Strong communication", priority=priority,
        kind="skill", terms=terms, skills=skills or [],
    )  # fmt: skip


def tree(
    bullets: list[str], *, skills: tuple[str, ...] = (), sections: bool = True,
    contact: bool = True,
    hidden: tuple[int, ...] = (),
) -> ContentTree:  # fmt: skip
    contacts: list[dict[str, Any]] = (
        [
            {"id": "c1", "kind": "contact", "fields": {"type": "email", "text": "a@example.com"}},
            {"id": "c2", "kind": "contact", "fields": {"type": "phone", "text": "(555) 010-0000"}},
        ]
        if contact else []
    )  # fmt: skip
    entry = {
        "id": "s1.e1", "kind": "entry",
        "fields": {"title": "Engineer", "org": "Examplecorp", "dates": "2021 - 2024"},
        "children": [
            {"id": f"s1.e1.b{i}", "kind": "bullet", "runs": [{"text": t}], "hidden": i in hidden}
            for i, t in enumerate(bullets)
        ],
    }  # fmt: skip
    children: list[dict[str, Any]] = [
        {"id": "h", "kind": "header", "fields": {"name": "Sam Example"}, "children": contacts},
        {"id": "s1", "kind": "section",
         "fields": {"title": "Experience" if sections else "Things", "type": "experience"
                    if sections else "custom"}, "children": [entry]},
    ]  # fmt: skip
    if sections:
        children += [
            {"id": "s2", "kind": "section", "fields": {"title": "Education", "type": "education"},
             "children": []},
            {"id": "s3", "kind": "section", "fields": {"title": "Skills", "type": "skills"},
             "children": [{"id": "s3.r1", "kind": "skills_row", "fields": {"label": "Tools"},
                           "items": list(skills) or ["Git"]}]},
        ]  # fmt: skip
    return ContentTree.model_validate({"root": {"id": "doc", "kind": "document",
                                                "children": children}})  # fmt: skip


def test_exact_jd_wording_counts_and_is_listed_for_highlighting() -> None:
    reqs = [req(1, ["Kubernetes"]), req(2, ["PostgreSQL"])]
    score = ats_score(tree(["Ran services on Kubernetes"]), reqs)
    hit = {h.requirement_id: h for h in score.keywords}
    assert hit["q_1"].found == "exact"
    assert hit["q_1"].matched == ["Kubernetes"]
    assert hit["q_2"].found == "missing"
    assert (score.must_found, score.must_total, score.keyword_score) == (1, 2, 50)


def test_another_spelling_of_the_same_skill_gets_half_credit() -> None:
    reqs = [req(1, ["Python 3"], skills=["Python"])]  # the JD's wording, then its skill
    score = ats_score(tree(["Wrote Python services"]), reqs)
    assert score.keywords[0].found == "equivalent"
    assert score.keywords[0].matched == []
    assert score.keyword_score == 50


def test_must_haves_weigh_three_times_nice_to_haves() -> None:
    reqs = [req(1, ["Go"]), req(2, ["Rust"], priority="nice")]
    assert ats_score(tree(["Built Go services"]), reqs).keyword_score == 75
    assert ats_score(tree(["Built Rust tools"]), reqs).keyword_score == 25


def test_hidden_text_does_not_count() -> None:
    reqs = [req(1, ["Kafka"])]
    assert ats_score(tree(["Streamed events with Kafka"]), reqs).keyword_score == 100
    assert ats_score(tree(["Streamed events with Kafka"], hidden=(0,)), reqs).keyword_score == 0


def test_a_term_inside_another_word_is_not_a_match() -> None:
    assert keyword_hits("Worked at Google on search", [req(1, ["Go"])])[1] == 0


def test_requirements_without_searchable_terms_are_left_out() -> None:
    reqs = [req(1, []), req(2, ["Python"])]
    score = ats_score(tree(["Wrote Python"]), reqs)
    assert score.unscored == 1
    assert [h.requirement_id for h in score.keywords] == ["q_2"]
    assert score.keyword_score == 100


def test_parseability_needs_standard_sections_and_contact_details() -> None:
    full = ats_score(tree(["x"]), [])
    assert full.parse_score == 100
    assert full.keyword_score is None
    assert full.score == 100  # nothing keyword-checkable: the parse part alone
    bare = ats_score(tree(["x"], sections=False, contact=False), [])
    assert bare.sections == {"experience": False, "education": False, "skills": False}
    assert bare.contact == {"email": False, "phone": False}
    assert bare.parse_score == 0


def test_the_total_is_eighty_percent_keywords_and_twenty_percent_parse() -> None:
    reqs = [req(1, ["Kubernetes"]), req(2, ["Terraform"])]
    assert ats_score(tree(["Kubernetes clusters"]), reqs).score == round(0.8 * 50 + 0.2 * 100)


def test_the_score_is_deterministic() -> None:
    reqs = [req(1, ["Python"]), req(2, ["AWS"], priority="nice")]
    doc = tree(["Python on AWS"])
    assert ats_score(doc, reqs) == ats_score(doc, reqs)

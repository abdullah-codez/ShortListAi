"""Role match (tailor/role.py, D-87). Synthetic people and companies only."""

from typing import Any

import pytest

from shortlist.docmodel.models import ContentTree
from shortlist.tailor.ats import ats_score
from shortlist.tailor.role import (
    RoleMatchOutput,
    decide,
    headline_op,
    keep_own_level,
    render_resume,
)
from shortlist.tailor.types import ClaimItem, Fact, Requirement

JD = "We are hiring an AI Engineer to build LLM products with Python and RAG."


def tree(headline: str | None = "GenAI Developer") -> ContentTree:
    contacts: list[dict[str, Any]] = [
        {"id": "c1", "kind": "contact", "fields": {"type": "email", "text": "sam@example.com"}},
    ]
    if headline is not None:
        contacts.insert(0, {"id": "c0", "kind": "contact",
                            "fields": {"type": "text", "text": headline}})  # fmt: skip
    return ContentTree.model_validate({"root": {"id": "doc", "kind": "document", "children": [
        {"id": "header", "kind": "header", "fields": {"name": "Sam Example"}, "children": contacts},
        {"id": "s1", "kind": "section", "fields": {"title": "Experience", "type": "experience"},
         "children": [{"id": "s1.e1", "kind": "entry",
                       "fields": {"title": "GenAI Developer", "org": "Examplecorp"},
                       "children": [{"id": "s1.e1.b1", "kind": "bullet",
                                     "runs": [{"text": "Built RAG chatbots in Python"}]}]}]},
    ]}})  # fmt: skip


REQS = [
    Requirement(id=f"q_{n}", text=t, priority="must", kind="skill", terms=[t], skills=[t])
    for n, t in enumerate(["Python", "RAG", "Kubernetes"], start=1)
]
FACT = Fact(id="f_1", kind="achievement", text="Built RAG chatbots in Python", source="resume",
            node_id="s1.e1.b1", skills=["Python"])  # fmt: skip


def items(met: int) -> list[ClaimItem]:
    return [
        ClaimItem(requirement_id=f"q_{n}", state="met" if n <= met else "gap",
                  match="direct" if n <= met else "none",
                  fact_ids=["f_1"] if n <= met else [], rationale="r")
        for n in range(1, 4)
    ]  # fmt: skip


def model(relation: str = "same", title: str = "AI Engineer", line: str | None = "c0") -> Any:
    return RoleMatchOutput.model_validate({"posting_title": title, "headline_id": line,
                                           "relation": relation, "reason": "r"})  # fmt: skip


def test_the_same_job_under_another_name_takes_the_postings_title() -> None:
    decision = decide(model(), JD, tree(), REQS, items(2))
    assert (decision.action, decision.posting_title, decision.headline) == (
        "rename", "AI Engineer", "GenAI Developer")  # fmt: skip
    op = headline_op(decision, items(2), REQS, {"f_1": FACT})
    assert op is not None
    assert (op.op, op.node_id, op.text, op.cites) == (
        "rewrite_headline", "c0", "AI Engineer", {"text": ["f_1"]})  # fmt: skip


def test_only_another_field_with_nothing_met_is_refused() -> None:
    assert decide(model("different"), JD, tree(), REQS, items(0)).action == "mismatch"
    # a weak match (one must-have met) is tailored, with the studio's warning (D-87)
    weak = decide(model("different"), JD, tree(), REQS, items(1))
    assert (weak.action, weak.relation) == ("keep", "different")


def test_no_rename_without_enough_evidence_or_a_real_title_line() -> None:
    assert decide(model(), JD, tree(), REQS, items(1)).action == "keep"  # 1 of 3 must-haves
    assert decide(model("related"), JD, tree(), REQS, items(3)).action == "keep"
    assert decide(model(title="Prompt Wizard"), JD, tree(), REQS, items(3)).action == "keep"
    tagline = tree("GenAI Developer | Python | LLMs")
    assert decide(model(), JD, tagline, REQS, items(3)).action == "keep"
    assert decide(model(line="c1"), JD, tree(), REQS, items(3)).action == "keep"  # the email
    assert decide(model(line=None), JD, tree(None), REQS, items(3)).action == "keep"


def test_entry_titles_are_shown_to_the_model_but_only_header_lines_can_change() -> None:
    shown = render_resume(tree())
    assert "[c0] header line: GenAI Developer" in shown
    assert "entry: GenAI Developer at Examplecorp" in shown
    assert "[s1.e1]" not in shown


def test_the_title_counts_in_the_ats_score() -> None:
    before = ats_score(tree(), REQS, "AI Engineer")
    after = ats_score(tree("AI Engineer"), REQS, "AI Engineer")
    assert (before.title_found, after.title_found) == (False, True)
    assert after.score - before.score == 10


def test_a_level_or_qualifier_the_person_lacks_is_never_taken() -> None:
    senior = "We are hiring a Senior AI Engineer to build LLM products with Python and RAG."
    assert (
        decide(model(title="Senior AI Engineer"), senior, tree(), REQS, items(3)).action == "keep"
    )
    qualified = "Hiring: AI Engineer (Healthcare) for LLM products with Python and RAG."
    out = decide(model(title="AI Engineer (Healthcare)"), qualified, tree(), REQS, items(3))
    assert out.action == "keep"


def test_a_level_the_person_already_holds_may_be_taken() -> None:
    senior = "We are hiring a Senior AI Engineer to build LLM products with Python and RAG."
    held = tree("Senior GenAI Developer")
    out = decide(model(title="senior ai engineer"), senior, held, REQS, items(3))
    assert (out.action, out.posting_title) == ("rename", "Senior AI Engineer")  # the posting's case


def test_a_slashed_title_is_a_title_and_the_persons_level_and_note_are_kept() -> None:
    jd = "Join us as an AI/ML Engineer building LLM products with Python and RAG."
    own = tree("Junior Machine Learning Engineer (Undergraduate)")
    out = decide(model(title="AI/ML Engineer"), jd, own, REQS, items(3))
    assert (out.action, out.new_headline) == ("rename", "Junior AI/ML Engineer (Undergraduate)")
    op = headline_op(out, items(3), REQS, {"f_1": FACT})
    assert op is not None
    assert op.text == "Junior AI/ML Engineer (Undergraduate)"


@pytest.mark.parametrize(
    ("headline", "title", "want"),
    [
        (
            "Junior ML Engineer (Undergraduate)",
            "AI/ML Engineer",
            "Junior AI/ML Engineer (Undergraduate)",
        ),
        ("ML Engineer", "AI Engineer", "AI Engineer"),
        ("Senior ML Engineer", "Senior AI Engineer", "Senior AI Engineer"),
        ("Solutions Architect", "Cloud Engineer", None),  # a role noun can't be carried
        ("Product Manager", "Product Owner", None),
        ("Head of Data", "Data Scientist", None),
        ("ML Engineer II", "AI Engineer", None),
        ("ML Intern", "AI Engineer", None),  # dropping "Intern" would inflate
        ("Lead ML Engineer", "Senior AI Engineer", None),  # two levels
    ],
)
def test_a_rename_keeps_the_persons_level_or_does_not_happen(
    headline: str, title: str, want: str | None
) -> None:
    assert keep_own_level(title, headline) == want


def test_a_spaced_slash_is_two_roles_not_one_title() -> None:
    jd = "We hire a Data Engineer / Analyst to build pipelines with Python and RAG."
    out = decide(model(title="Data Engineer / Analyst"), jd, tree("Data Engineer"), REQS, items(3))
    assert out.action == "keep"

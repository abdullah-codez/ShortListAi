"""Facts (anchoring), JD analysis (term guard), equivalents and the small linter (M3-T2..T4)."""

import pytest

from shortlist.docmodel.models import ContentTree
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import RunCtx
from shortlist.rules.canon import EQUIVALENTS, equivalent
from shortlist.rules.linter import lint_bullet
from shortlist.tailor.facts import (
    FactsOutput,
    RawFact,
    answer_fact,
    extract_context_facts,
    extract_resume_facts,
    fact_nodes,
    numbers_in,
    render_content,
)
from shortlist.tailor.jd import (
    JdTooLong,
    RawRequirement,
    RequirementsOutput,
    analyze_jd,
    in_text,
)
from shortlist.tailor.types import Card
from tests.aio import sync

RUN = RunCtx()


def tree() -> ContentTree:
    return ContentTree.model_validate({"root": {"id": "doc", "kind": "document", "children": [
        {"id": "header", "kind": "header", "fields": {"name": "Casey Brennan"}, "children": []},
        {"id": "s1", "kind": "section", "fields": {"type": "experience", "title": "Experience"},
         "children": [
            {"id": "s1.e1", "kind": "entry",
             "fields": {"title": "Backend Engineer", "org": "Northwind Labs",
                        "dates": "2020 - 2022"},
             "children": [
                {"id": "s1.e1.b1", "kind": "bullet", "runs": [
                    {"text": "Built a billing service in Python that cut latency by 40%"}]},
                {"id": "s1.e1.b2", "kind": "bullet", "hidden": True,
                 "runs": [{"text": "Secret hidden claim about Kubernetes"}]},
            ]},
         ]},
        {"id": "s2", "kind": "section", "fields": {"type": "skills", "title": "Skills"},
         "children": [
            {"id": "s2.r1", "kind": "skills_row", "fields": {"label": "Languages"},
             "items": ["Python", "Go", "SQL"]},
         ]},
    ]}})  # fmt: skip


@sync
async def test_a_quote_in_the_node_becomes_an_anchored_fact_with_skills_and_numbers() -> None:
    port = FakeModelPort([FactsOutput(facts=[
        RawFact(node_id="s1.e1.b1", kind="achievement", skills=["Python", "Kubernetes"],
                quote="Built a billing service in Python  that cut latency by 40%"),
    ])])  # fmt: skip
    got = await extract_resume_facts(port, tree(), run=RUN)
    (fact,) = got.facts
    assert fact.id == "f_1"
    assert fact.source == "resume"
    assert fact.node_id == "s1.e1.b1"
    assert (
        fact.text == "Built a billing service in Python that cut latency by 40%"
    )  # whitespace-normalised
    assert fact.span == (0, len(fact.text))
    assert fact.skills == ["Python"]  # "Kubernetes" was proposed but the quote doesn't show it
    assert fact.numbers == ["40%"]
    assert fact.period == "2020 - 2022"
    assert "[s1.e1.b1] Built a billing service" in port.calls[0].inputs["content"]


@sync
async def test_an_unanchored_quote_is_dropped_never_repaired() -> None:
    port = FakeModelPort([FactsOutput(facts=[
        RawFact(node_id="s1.e1.b1", quote="Led a team of 12 engineers"),  # not in the node
        RawFact(node_id="s1.e1.b1", quote="billing service in Python"),  # anchored
        RawFact(node_id="s1.e1.b1", quote="billing service in Python"),  # a duplicate
        RawFact(node_id="nope", quote="anything"),  # no such node
        RawFact(node_id="s1.e1.b2", quote="Secret hidden claim"),  # hidden: not a claim
    ])])  # fmt: skip
    got = await extract_resume_facts(port, tree(), run=RUN)
    assert [f.text for f in got.facts] == ["billing service in Python"]
    assert got.dropped == 4


def test_hidden_nodes_and_headers_are_not_offered_to_the_model() -> None:
    ids = [n.id for n, _ in fact_nodes(tree())]
    assert ids == ["s1.e1", "s1.e1.b1", "s2.r1"]
    assert "Secret" not in render_content(fact_nodes(tree()))


@sync
async def test_skills_rows_use_the_row_matcher() -> None:
    port = FakeModelPort([FactsOutput(facts=[
        RawFact(node_id="s2.r1", quote="Languages Python Go SQL", kind="skill_use"),
    ])])  # fmt: skip
    (fact,) = (await extract_resume_facts(port, tree(), run=RUN)).facts
    assert {"Python", "Go", "SQL"} <= set(fact.skills)


@sync
async def test_context_facts_are_anchored_in_the_context_text() -> None:
    context = "I know basic  Docker and deployed small apps to AWS EC2."
    port = FakeModelPort([FactsOutput(facts=[
        RawFact(node_id="context", quote="basic Docker", kind="skill_use", skills=["Docker"]),
        RawFact(node_id="context", quote="Kubernetes in production"),  # invented
    ])])  # fmt: skip
    got = await extract_context_facts(port, context, first_id=5, run=RUN)
    (fact,) = got.facts
    assert (fact.id, fact.source, fact.node_id) == ("f_5", "context", None)
    assert fact.text == "basic Docker"
    assert fact.skills == ["Docker"]
    assert got.dropped == 1


def test_an_answer_becomes_a_fact_but_a_no_or_a_skip_makes_none() -> None:
    card = Card(id="c1", type="yes_no", question="Have you used Kubernetes?", why="x",
                key="skill:Kubernetes")  # fmt: skip
    fact = answer_fact(card, True, fact_id="f_9", answer_id="a1")
    assert fact is not None
    assert fact.source == "answer"
    assert fact.skills == ["Kubernetes"]
    for nothing in (False, None, "", "  "):  # REVISED.md §1: skipped means "do not claim"
        assert answer_fact(card, nothing, fact_id="f_10", answer_id="a2") is None
    number = Card(id="c2", type="number", question="How many users?", why="x", key="metric:r:n")
    assert answer_fact(number, 2000, fact_id="f_11", answer_id="a3") is None  # 2000 what?
    got = answer_fact(number, "2000 users", fact_id="f_11", answer_id="a3")
    assert got is not None
    assert got.numbers == ["2000"]
    pct = Card(id="c3", type="number", question="By how much?", why="x", key="metric:r:n", unit="%")
    pct_fact = answer_fact(pct, 40, fact_id="f_12", answer_id="a4")
    assert pct_fact is not None
    assert pct_fact.numbers == ["40%"]  # the unit travels with the number


def test_numbers_are_read_as_written() -> None:
    assert numbers_in("cut cost 40% and saved $2M across 100,000 users, 3x faster") == [
        "40%", "$2M", "100,000", "3x",
    ]  # fmt: skip


# ------------------------------------------------------------------ JD analysis


JD = "Required: 3+ years of Python and Kubernetes. Nice to have: Pinecone. We value clean code."


@sync
async def test_terms_must_occur_in_the_posting() -> None:
    port = FakeModelPort([RequirementsOutput(requirements=[
        RawRequirement(text="Python experience", priority="must", kind="skill",
                       terms=["Python", "Rust"], years=3),  # Rust isn't in the posting
        RawRequirement(text="Vector databases", priority="nice", kind="skill", terms=["Pinecone"]),
        RawRequirement(text="Clean code", priority="nice", terms=["clean code", "Terraform"]),
    ])])  # fmt: skip
    reqs = await analyze_jd(port, JD, run=RUN)
    assert [r.id for r in reqs] == ["q_1", "q_2", "q_3"]
    assert reqs[0].terms == ["Python"]
    assert reqs[0].skills == ["Python"]
    assert reqs[0].years == 3
    assert reqs[1].priority == "nice"
    assert reqs[2].terms == ["clean code"]  # the invented Terraform is gone


@sync
async def test_the_requirement_count_is_capped_and_a_long_posting_is_refused() -> None:
    many = [RawRequirement(text=f"Req {i}", priority="nice") for i in range(40)]
    port = FakeModelPort([RequirementsOutput(requirements=many)])
    assert len(await analyze_jd(port, JD, run=RUN)) == 25
    with pytest.raises(JdTooLong):
        await analyze_jd(FakeModelPort([]), "word " * 5000, run=RUN)


def test_term_matching_is_symbol_aware() -> None:
    assert in_text("C++", "We use C++ and Go")
    assert not in_text("Go", "Google Cloud")
    assert in_text("python", "PYTHON developer")
    assert not in_text("", "anything")


# ------------------------------------------------------------------ equivalents


def test_equivalents_go_specific_to_general_only() -> None:
    assert equivalent("vector database", "Pinecone")
    assert equivalent("Python", "python")
    assert not equivalent("Pinecone", "vector database")  # general -> specific: never
    assert not equivalent("Kubernetes", "Docker")  # sideways: never
    assert not equivalent("Docker", "Kubernetes")
    assert not equivalent("", "Pinecone")


def test_every_listed_pair_is_specific_to_general() -> None:
    for specific, generals in EQUIVALENTS.items():
        for general in generals:
            assert general not in EQUIVALENTS or specific not in EQUIVALENTS[general], (
                specific,
                general,
            )
    assert len(EQUIVALENTS) <= 30  # a small seed (REVISED.md §6)


# ------------------------------------------------------------------ linter


@pytest.mark.parametrize(
    ("text", "rule"),
    [("Built a service for [X%] faster builds", "P1"), ("Cut latency by %", "N1"),
     ("I built a service", "B2"), ("Helped build a service", "B3"),
     ("Leveraged Go to build a service", "B4"), ("Successfully built a service", "B5"),
     ("Built it with React.js", "B8"), ("", "B1")],
)  # fmt: skip
def test_each_error_rule_catches_its_problem(text: str, rule: str) -> None:
    assert rule in {i.rule for i in lint_bullet(text)}


@pytest.mark.parametrize(
    "text",
    [
        "Built a billing service in Python that cut latency by 40%",
        "Designed an I/O scheduler",
        "Reduced cloud spend by $2M across 12 teams",
        "Deployed models with PyTorch",
    ],
)
def test_clean_bullets_pass(text: str) -> None:
    assert lint_bullet(text) == []


@sync
async def test_a_skills_row_fact_claims_only_whole_items() -> None:
    """A substring is not a skill: "R" is not in "Redis", "Go" not in "Google Cloud"."""
    row = ContentTree.model_validate({"root": {"id": "doc", "kind": "document", "children": [
        {"id": "header", "kind": "header", "fields": {"name": "A B"}, "children": []},
        {"id": "s1", "kind": "section", "fields": {"type": "skills", "title": "Skills"},
         "children": [{"id": "s1.r1", "kind": "skills_row", "fields": {"label": "Tools"},
                       "items": ["R", "Go", "C", "Docker", "Redis", "Google Cloud"]}]},
    ]}})  # fmt: skip
    port = FakeModelPort([FactsOutput(facts=[
        RawFact(node_id="s1.r1", quote="Docker Redis Google Cloud", kind="skill_use"),
    ])])  # fmt: skip
    (fact,) = (await extract_resume_facts(port, row, run=RUN)).facts
    assert set(fact.skills) == {"Docker", "Redis", "Google Cloud"}  # not R, Go or C


@sync
async def test_context_that_says_what_the_user_lacks_or_is_learning_is_not_a_fact() -> None:
    context = "No Kubernetes experience. I'm learning Rust. I used Docker for two years."
    port = FakeModelPort([FactsOutput(facts=[
        RawFact(node_id="context", quote="No Kubernetes experience", skills=["Kubernetes"]),
        RawFact(node_id="context", quote="I'm learning Rust", skills=["Rust"]),
        RawFact(node_id="context", quote="I used Docker for two years", skills=["Docker"]),
    ])])  # fmt: skip
    got = await extract_context_facts(port, context, first_id=1, run=RUN)
    assert [f.text for f in got.facts] == ["I used Docker for two years"]
    assert got.dropped == 2


def test_a_yes_no_card_takes_a_short_note_through_the_api_check() -> None:
    from shortlist.api.errors import ApiError
    from shortlist.api.routes.tailor import _checked

    card = {"id": "c1", "type": "yes_no"}
    assert _checked(card, True) is True
    assert _checked(card, "used it on a hackathon") == "used it on a hackathon"
    assert _checked(card, None) is None
    for bad in ("", "  ", "x" * 301, 5):
        with pytest.raises(ApiError):
            _checked(card, bad)

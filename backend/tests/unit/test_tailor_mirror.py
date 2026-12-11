"""Job wording for met requirements (tailor/mirror.py, D-86). Synthetic content only."""

import uuid

from shortlist.docmodel.models import EditOp
from shortlist.docmodel.tree import walk
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import RunCtx
from shortlist.tailor.edits import EditsOutput, SupportOutput, tailor_edits, vet
from shortlist.tailor.mirror import card_term, merge, mirror_ops, with_gains
from shortlist.tailor.types import Card, ClaimItem, Fact, Requirement
from tests.aio import sync
from tests.unit.test_tailor_edits import FACTS, RUN, base


def req(terms: list[str], skills: list[str] | None = None, rid: str = "q_9") -> Requirement:
    return Requirement(id=rid, text=" / ".join(terms), priority="must", kind="skill",
                       terms=terms, skills=skills or [])  # fmt: skip


def met(rid: str = "q_9", state: str = "met", facts: tuple[str, ...] = ("f_1",)) -> ClaimItem:
    return ClaimItem.model_validate({"requirement_id": rid, "state": state, "match": "direct",
                                     "fact_ids": list(facts), "rationale": "r"})  # fmt: skip


RELATIONAL = req(["relational databases"])


def test_a_met_requirement_in_other_words_gets_the_jobs_term_citing_the_fact() -> None:
    adds = mirror_ops(base().tree, [RELATIONAL], [met()], FACTS)
    assert adds == {"s4.r2": [("relational databases", ["f_1"], "relational databases")]}


def test_nothing_is_added_unless_the_requirement_is_met() -> None:
    for state in ("confirm", "gap"):
        facts = ("f_1",) if state == "confirm" else ()
        assert mirror_ops(base().tree, [RELATIONAL], [met(state=state, facts=facts)], FACTS) == {}


def test_a_term_no_cited_fact_shows_is_never_added() -> None:
    k8s = req(["Kubernetes"], ["Kubernetes"])
    assert mirror_ops(base().tree, [k8s], [met()], FACTS) == {}


def test_wording_already_on_the_page_is_left_alone() -> None:
    assert mirror_ops(base().tree, [req(["FastAPI"], ["FastAPI"])], [met()], FACTS) == {}


def test_a_phrase_is_not_a_skill_and_stays_out_of_the_skills_row() -> None:
    long = req(["experience designing relational databases at scale"])
    assert mirror_ops(base().tree, [long], [met()], FACTS) == {}


def test_one_term_per_requirement_and_never_twice() -> None:
    twice = [RELATIONAL, req(["relational databases"], rid="q_10")]
    items = [met(), met("q_10")]
    adds = mirror_ops(base().tree, twice, items, FACTS)
    assert [t for terms in adds.values() for t, _, _ in terms] == ["relational databases"]


def test_merged_into_the_models_own_op_on_that_row() -> None:
    tree = base().tree
    row = next(n for n in walk(tree.root) if n.id == "s4.r2")
    first = ["FastAPI", *[i for i in row.items if i != "FastAPI"]]
    own = EditOp(op_id="e1", op="rewrite_skills_row", node_id="s4.r2", items=first,
                 reason="order")  # fmt: skip
    out = merge([own], mirror_ops(tree, [RELATIONAL], [met()], FACTS), tree)
    assert len(out) == 1
    assert out[0].items is not None
    assert out[0].items[-1] == "relational databases"
    assert out[0].cites == {"relational databases": ["f_1"]}
    kept, dropped = vet(out, tree, FACTS, [RELATIONAL])
    assert (len(kept), dropped) == (1, [])


def test_the_tailored_version_carries_the_term_as_a_pending_change() -> None:
    port = FakeModelPort([EditsOutput(ops=[]), SupportOutput(results=[])])
    ctx = RunCtx(run_id=RUN, resume_id=uuid.uuid4(), user_id=uuid.uuid4())
    result = sync(tailor_edits)(port, base(), [RELATIONAL], [met()], list(FACTS.values()),
                                run_id=RUN, run=ctx)  # fmt: skip
    row = next(n for n in walk(result.version.tree.root) if n.id == "s4.r2")
    assert "relational databases" in row.items
    assert [c.status for c in result.version.changes] == ["pending"]


# ---------------------------------------------------------------------------- what a yes is worth


def card(rid: str) -> Card:
    return Card(id="c1", type="yes_no", question="Have you used Kubernetes?", why="Lets it.",
                key="skill:kubernetes", requirement_id=rid)  # fmt: skip


def test_a_skill_card_says_what_a_yes_adds_to_the_score() -> None:
    k8s = req(["Kubernetes"], ["Kubernetes"], rid="q_1")
    [out] = with_gains([card("q_1")], [k8s, RELATIONAL], base().tree)
    assert "Kubernetes" in out.why
    gain = int(out.why.rsplit("+", 1)[1].rstrip("."))
    assert gain == 40  # one of two equal must-haves found: keyword part 0 -> 50, times 0.8


def test_no_promise_when_a_yes_cannot_put_the_term_on_the_page() -> None:
    years = Requirement(id="q_9", text="3+ years of Kubernetes", priority="must", kind="skill",
                        terms=["Kubernetes"], skills=["Kubernetes"], years=3)  # fmt: skip
    prod = req(["Kubernetes"], ["Kubernetes"]).model_copy(
        update={"text": "Production Kubernetes experience"})  # fmt: skip
    for r in (years, prod):
        assert with_gains([card("q_9")], [r], base().tree)[0].why == "Lets it."
    assert card_term(req(["container platforms"], ["Kubernetes"])) is None


def test_a_yes_lands_the_promised_term_on_the_page() -> None:
    k8s = req(["Kubernetes"], ["Kubernetes"])
    yes = Fact(id="f_a1", kind="skill_use", text="Kubernetes: yes", source="answer",
               skills=["kubernetes"])  # fmt: skip
    adds = mirror_ops(base().tree, [k8s], [met(facts=("f_a1",))], {**FACTS, "f_a1": yes})
    assert [t for terms in adds.values() for t, _, _ in terms] == [card_term(k8s)]


def test_no_promise_when_the_requirement_names_several_skills() -> None:
    both = req(["Docker", "Kubernetes"], ["Docker", "Kubernetes"])  # a yes to one can't meet it
    assert card_term(both) is None


def test_a_new_op_never_takes_a_writer_ops_id() -> None:
    tree = base().tree
    theirs = EditOp(op_id="kw1", op="move", node_id="s2.e1.b2", parent_id="s2.e1", reason="x")
    out = merge([theirs], mirror_ops(tree, [RELATIONAL], [met()], FACTS), tree)
    assert [o.op_id for o in out] == ["kw1", "kw2"]


def test_the_jobs_abbreviation_is_added_when_the_page_spells_it_out() -> None:
    nlp = Fact(id="f_9", kind="achievement", source="resume", node_id="s2.e1.b1",
               text="Built natural language processing pipelines for course feedback")  # fmt: skip
    adds = mirror_ops(base().tree, [req(["NLP"], ["NLP"])], [met(facts=("f_9",))],
                      {**FACTS, "f_9": nlp})  # fmt: skip
    assert [t for terms in adds.values() for t, _, _ in terms] == ["NLP"]
    # never an unrelated pair: "ML" is not shown by natural language processing
    assert mirror_ops(base().tree, [req(["ML"], ["ML"])], [met(facts=("f_9",))],
                      {**FACTS, "f_9": nlp}) == {}  # fmt: skip

"""The keyword picker (tailor/picker.py, D-88). Synthetic content only."""

from shortlist.tailor.claim_map import SavedAnswer
from shortlist.tailor.mirror import mirror_ops
from shortlist.tailor.picker import apply_picks, keyword_card, options, ticked, with_picker
from shortlist.tailor.types import Card, ClaimItem, Fact, Requirement
from tests.unit.test_tailor_edits import FACTS, base


def req(rid: str, terms: list[str], *, priority: str = "must", text: str | None = None,
        years: int | None = None) -> Requirement:  # fmt: skip
    return Requirement.model_validate({
        "id": rid, "text": text or " / ".join(terms), "priority": priority, "kind": "skill",
        "terms": terms, "skills": terms, "years": years})  # fmt: skip


def item(rid: str, state: str = "gap") -> ClaimItem:
    facts = ["f_1"] if state != "gap" else []
    return ClaimItem.model_validate({"requirement_id": rid, "state": state, "match": "none",
                                     "fact_ids": facts, "rationale": "r"})  # fmt: skip


K8S = req("q_1", ["Kubernetes"])
AWS = req("q_2", ["AWS", "GCP"], priority="nice")
YEARS = req("q_3", ["Terraform"], years=3)
PROD = req("q_4", ["Kafka"], text="Kafka in production")
FAST = req("q_5", ["FastAPI"])  # already on the page


def test_offers_unshown_terms_musts_first_with_their_gain() -> None:
    reqs = [AWS, K8S, FAST]
    got = options(reqs, [item("q_2"), item("q_1"), item("q_5", "met")], [], base().tree)
    assert [o.term for o in got] == ["Kubernetes", "AWS", "GCP"]
    assert got[0].gain > got[1].gain > 0


def test_never_offers_years_production_or_a_term_the_user_said_no_to() -> None:
    reqs = [K8S, YEARS, PROD]
    saved = [SavedAnswer("skill:kubernetes", False, "Have you used Kubernetes?")]
    items = [item("q_1"), item("q_3"), item("q_4")]
    assert options(reqs, items, saved, base().tree) == []


def test_a_tick_meets_the_requirement_citing_its_fact_and_reaches_the_skills_row() -> None:
    items = apply_picks([K8S, AWS], [item("q_1"), item("q_2")], {"kubernetes": "r_k1"})
    assert (items[0].state, items[0].fact_ids) == ("met", ["r_k1"])
    assert items[1].state == "gap"  # unticked: never claimed
    fact = Fact(id="r_k1", kind="skill_use", text="Have you used Kubernetes? yes",
                source="answer", answer_id="a1", skills=["Kubernetes"])  # fmt: skip
    adds = mirror_ops(base().tree, [K8S], items[:1], {**FACTS, "r_k1": fact})
    assert [t for terms in adds.values() for t, _, _ in terms] == ["Kubernetes"]


def test_a_tick_never_meets_a_years_requirement() -> None:
    out = apply_picks([YEARS], [item("q_3")], {"terraform": "r_k1"})
    assert out[0].state == "gap"


def test_only_offered_terms_count_as_ticked() -> None:
    card = keyword_card(options([K8S], [item("q_1")], [], base().tree))
    assert card is not None
    assert ticked(card, ["kubernetes", "Rust"]) == ["Kubernetes"]
    assert ticked(card, "Kubernetes") == []


def test_the_picker_replaces_yes_no_cards_for_the_same_requirement() -> None:
    card = keyword_card(options([K8S], [item("q_1", "confirm")], [], base().tree))
    yes_no = Card(id="c1", type="yes_no", question="Have you used Kubernetes?", why="w",
                  key="skill:kubernetes", requirement_id="q_1")  # fmt: skip
    other = yes_no.model_copy(update={"id": "c2", "requirement_id": "q_9", "key": "skill:x"})
    assert [c.id for c in with_picker([yes_no, other], card)] == ["kw", "c2"]
    assert with_picker([yes_no], None) == [yes_no]


def test_never_offers_a_degree_credential_knockout_or_non_skill_term() -> None:
    degree = req("q_6", ["Computer Science"]).model_copy(
        update={"kind": "education", "skills": [], "text": "BSc in Computer Science"}
    )
    cert = degree.model_copy(update={"id": "q_7", "kind": "credential", "terms": ["AWS Certified"]})
    clearance = K8S.model_copy(update={"id": "q_8", "knockout": True})
    phrase = req("q_9", ["building scalable systems"]).model_copy(update={"skills": []})
    reqs = [degree, cert, clearance, phrase]
    items = [item(r.id) for r in reqs]
    assert options(reqs, items, [], base().tree) == []
    picks = {"computer science": "r1", "aws certified": "r2", "kubernetes": "r3"}
    assert all(i.state == "gap" for i in apply_picks(reqs, items, picks))

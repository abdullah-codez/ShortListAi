"""The claim map guard and the cards (M3-T5): what may be claimed, and what is asked."""

from shortlist.docmodel.models import ContentTree
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import RunCtx
from shortlist.tailor.claim_map import (
    ClaimMapOutput,
    ModelClaim,
    SavedAnswer,
    apply_answers,
    build_cards,
    card_nodes,
    claim_map,
    guard_claims,
    render_answers,
    render_facts,
    render_requirements,
    skill_key,
    years_covered,
)
from shortlist.tailor.facts import answer_fact
from shortlist.tailor.types import Card, ClaimItem, Fact, Requirement
from tests.aio import sync

YEAR = 2026
EN_DASH = chr(0x2013)


def req(rid: str, text: str, *, skills: list[str] | None = None, priority: str = "must",
        kind: str = "skill", years: int | None = None) -> Requirement:  # fmt: skip
    return Requirement.model_validate({"id": rid, "text": text, "priority": priority,
                                       "kind": kind, "terms": skills or [],
                                       "skills": skills or [], "years": years})  # fmt: skip


def fact(fid: str, text: str, *, skills: list[str] | None = None, node: str | None = None,
         kind: str = "achievement", period: str | None = None, numbers: list[str] | None = None,
         source: str = "resume") -> Fact:  # fmt: skip
    return Fact.model_validate({"id": fid, "kind": kind, "text": text, "source": source,
                                "node_id": node, "skills": skills or [],
                                "numbers": numbers or [], "period": period})  # fmt: skip


def claim(rid: str, state: str, fact_ids: list[str], match: str = "direct",
          relevance: float = 0.8) -> ModelClaim:  # fmt: skip
    return ModelClaim.model_validate({"requirement_id": rid, "state": state, "match": match,
                                      "fact_ids": fact_ids, "rationale": "because",
                                      "relevance": relevance})  # fmt: skip


FACTS = [
    fact("f_1", "Full Stack Web Developer with 2 years of experience", kind="role"),
    fact("f_2", "Built a local LangGraph agent", skills=["LangGraph"], node="s1.e1.b1"),
    fact(
        "f_3",
        "Basic Docker; deployed small apps to AWS EC2",
        skills=["Docker", "AWS"],
        node="s1.e1.b2",
        kind="skill_use",
    ),
    fact("f_4", "Used Pinecone for semantic search", node="s1.e1.b3"),
]


# ------------------------------------------------------------------ the guard


def test_the_trap_requirement_cannot_be_met_by_two_years() -> None:
    reqs = [req("q_1", "3+ years of software engineering", kind="experience", years=3)]
    got = guard_claims(reqs, FACTS, [claim("q_1", "met", ["f_1"])], [], this_year=YEAR)
    assert got.items[0].state == "gap"
    assert got.items[0].fact_ids == []
    assert got.downgraded == 1


def test_years_are_added_from_entry_periods_and_overlaps_count_once() -> None:
    old = fact("f_9", "x", period=f"Aug. 2018 {EN_DASH} May 2021")
    now = fact("f_10", "y", period=f"June 2020 {EN_DASH} Present")
    assert years_covered([old], YEAR) == 2  # 33 months, rounded down
    assert years_covered([old, now], YEAR) == 7  # Aug 2018 -> Jan 2026, the overlap not doubled
    assert years_covered([fact("f_11", "z")], YEAR) == 0  # no period: no years
    assert years_covered([fact("f_12", "z", period="May 2021")], YEAR) == 0


def test_enough_years_in_cited_periods_may_be_met() -> None:
    reqs = [req("q_1", "3+ years", kind="experience", years=3)]
    facts = [fact("f_9", "Worked as a developer", kind="role", period="2019 - Present")]
    got = guard_claims(reqs, facts, [claim("q_1", "met", ["f_9"])], [], this_year=YEAR)
    assert got.items[0].state == "met"


def test_met_needs_a_cited_fact_that_shows_the_skill() -> None:
    reqs = [
        req("q_1", "Kubernetes", skills=["Kubernetes"]),
        req("q_2", "LangGraph", skills=["LangGraph"]),
    ]
    items = [claim("q_1", "met", ["f_3"], match="adjacent"), claim("q_2", "met", ["f_2"])]
    got = guard_claims(reqs, FACTS, items, [], this_year=YEAR).items
    assert (got[0].state, got[0].match) == ("confirm", "adjacent")  # Docker is not Kubernetes
    assert got[1].state == "met"
    direct = guard_claims(reqs[:1], FACTS, [claim("q_1", "met", ["f_3"], match="direct")], [])
    assert direct.items[0].state == "gap"  # no adjacent excuse: nothing supports it


def test_a_specific_tool_may_satisfy_the_general_requirement_but_not_the_reverse() -> None:
    general = [req("q_1", "vector database", skills=["vector database"])]
    ok = guard_claims(general, FACTS, [claim("q_1", "met", ["f_4"], match="equivalent")], [])
    assert ok.items[0].state == "met"  # Pinecone in the quote -> vector database
    specific = [req("q_1", "Pinecone", skills=["Pinecone"])]
    facts = [fact("f_5", "Built a vector database layer", node="n")]
    bad = guard_claims(specific, facts, [claim("q_1", "met", ["f_5"])], [])
    assert bad.items[0].state == "gap"  # a vector database is not Pinecone


def test_unknown_fact_ids_are_dropped_and_a_skipped_requirement_is_a_gap() -> None:
    reqs = [req("q_1", "LangGraph", skills=["LangGraph"]), req("q_2", "Rust", skills=["Rust"])]
    got = guard_claims(reqs, FACTS, [claim("q_1", "met", ["f_2", "f_99", "f_2"])], [])
    assert got.items[0].fact_ids == ["f_2"]
    assert (got.items[1].state, got.items[1].rationale) == ("gap", "not assessed")


def test_a_skill_the_user_said_no_to_is_a_gap_and_never_asked_again() -> None:
    reqs = [req("q_1", "Kubernetes", skills=["Kubernetes"])]
    items = [claim("q_1", "confirm", ["f_3"], match="adjacent")]
    for value in (False, None):
        answers = [SavedAnswer(skill_key("Kubernetes"), value)]
        got = guard_claims(reqs, FACTS, items, answers)
        assert got.items[0].state == "gap"
        assert build_cards(reqs, FACTS, got, answers, resume_id="r1", bullets={}) == []
    yes = guard_claims(reqs, FACTS, items, [SavedAnswer(skill_key("Kubernetes"), True)])
    assert yes.items[0].state == "confirm"  # a yes is a fact, which the model cites to say `met`


# ------------------------------------------------------------------ cards


def test_a_confirm_item_becomes_a_plain_second_person_skill_card() -> None:
    reqs = [req("q_1", "Kubernetes", skills=["Kubernetes"])]
    guarded = guard_claims(reqs, FACTS, [claim("q_1", "confirm", ["f_3"], match="adjacent")], [])
    (card,) = build_cards(reqs, FACTS, guarded, [], resume_id="r1", bullets={})
    assert card.id == "c1"
    assert card.type == "yes_no"
    assert card.question == "Have you used Kubernetes, even in a side project?"
    assert card.key == "skill:kubernetes"
    assert len(card.question) <= 120
    assert len(card.why) <= 100


def test_cards_are_ranked_capped_at_five_and_answered_keys_never_come_back() -> None:
    reqs = [req(f"q_{n}", f"Tool{n}", skills=[f"Tool{n}"], priority="must" if n % 2 else "nice")
            for n in range(1, 9)]  # fmt: skip
    facts = [fact(f"f_{n}", f"Used Tool{n}", skills=[f"Tool{n}"]) for n in range(1, 9)]
    items = [claim(f"q_{n}", "confirm", [f"f_{n}"], match="adjacent", relevance=0.5 + n / 20)
             for n in range(1, 9)]  # fmt: skip
    guarded = guard_claims(reqs, facts, items, [])
    cards = build_cards(reqs, facts, guarded, [], resume_id="r1", bullets={})
    assert len(cards) == 5
    assert [c.id for c in cards] == ["c1", "c2", "c3", "c4", "c5"]
    assert all(cards[i].value >= cards[i + 1].value for i in range(4))
    must_keys = {f"skill:tool{n}" for n in (1, 3, 5, 7)}
    assert {c.key for c in cards[:4]} == must_keys  # must-haves (weight 3) outrank nice (weight 1)
    answered = [SavedAnswer(cards[0].key, True)]
    again = build_cards(reqs, facts, guarded, answered, resume_id="r1", bullets={})
    assert cards[0].key not in {c.key for c in again}


def test_metric_and_ownership_cards_come_from_the_bullets_behind_met_items() -> None:
    reqs = [req(f"q_{n}", f"Skill{n}", skills=[f"Skill{n}"]) for n in range(1, 6)]
    texts = {
        "n1": "Built a pipeline in Skill1 for the sales team",
        "n2": "Built a service in Skill2 that sends the invoices",
        "n3": "Cut cost by 40% with Skill3 across all the stores",
        "n4": "Helped migrate Skill4 jobs to the new cluster",
        "n5": "Wrote Skill5 tests for the checkout and the cart",
    }
    facts = [
        fact(f"f_{n}", texts[f"n{n}"], skills=[f"Skill{n}"], node=f"n{n}",
             numbers=["40%"] if n == 3 else None)
        for n in range(1, 6)
    ]  # fmt: skip
    items = [claim(f"q_{n}", "met", [f"f_{n}"], relevance=0.9 - n / 20) for n in range(1, 6)]
    guarded = guard_claims(reqs, facts, items, [])
    cards = build_cards(reqs, facts, guarded, [], resume_id="r1", bullets=texts)
    by_key = {c.key: c for c in cards}
    assert "own:r1:n4" in by_key  # an ambiguous verb: what was your part?
    assert by_key["own:r1:n4"].type == "short_text"
    assert by_key["own:r1:n4"].context == texts["n4"]
    metrics = [c for c in cards if c.type == "number"]
    assert {c.node_id for c in metrics} <= {"n1", "n2", "n5"}  # never the bullet that has a number
    assert len(metrics) <= 3
    for c in metrics:  # says what number helps, shows the bullet apart, gives a generic example
        assert "how many" in c.question.lower()
        assert '"' not in c.question
        assert c.context == texts[str(c.node_id)]
        assert c.hint
        assert len(c.hint) <= 100
    assert all(len(c.question) <= 120 for c in cards)


def test_skills_rows_entries_and_tech_lists_are_never_asked_for_a_number() -> None:
    tree = ContentTree.model_validate({"root": {"id": "d", "kind": "document", "children": [
        {"id": "h", "kind": "header", "fields": {"name": "A B"}},
        {"id": "s1", "kind": "section", "fields": {"title": "Skills", "type": "skills"},
         "children": [{"id": "s1.r1", "kind": "skills_row", "fields": {"label": "Languages"},
                       "items": ["Python", "Java", "SQL"]}]},
        {"id": "s2", "kind": "section", "fields": {"title": "Work", "type": "experience"},
         "children": [{"id": "s2.e1", "kind": "entry",
                       "fields": {"title": "Developer", "org": "Acme Analytics Group"},
                       "children": [
                           {"id": "s2.e1.b1", "kind": "bullet",
                            "runs": [{"text": "FastAPI, Flask, Spring Boot, REST APIs"}]},
                           {"id": "s2.e1.b2", "kind": "bullet",
                            "runs": [{"text": "Built the billing service in FastAPI for clients"}]},
                           {"id": "s2.e1.b3", "kind": "bullet", "hidden": True,
                            "runs": [{"text": "Wrote the onboarding guide for new hires"}]},
                       ]}]},
    ]}})  # fmt: skip
    bullets = card_nodes(tree)
    assert set(bullets) == {"s2.e1.b2"}
    reqs = [req("q_1", "Python", skills=["Python"]), req("q_2", "FastAPI", skills=["FastAPI"]),
            req("q_3", "Leadership", kind="experience")]  # fmt: skip
    facts = [
        fact("f_1", "Python Java SQL", skills=["Python"], node="s1.r1"),
        fact("f_2", "FastAPI, Flask, Spring Boot, REST APIs", skills=["FastAPI"], node="s2.e1.b1"),
        fact("f_3", "Developer Acme Analytics Group", kind="role", node="s2.e1"),
        fact("f_4", "Built the billing service in FastAPI", skills=["FastAPI"], node="s2.e1.b2"),
    ]
    items = [claim("q_1", "met", ["f_1"]), claim("q_2", "met", ["f_2", "f_4"]),
             claim("q_3", "met", ["f_3"])]  # fmt: skip
    guarded = guard_claims(reqs, facts, items, [])
    cards = build_cards(reqs, facts, guarded, [], resume_id="r1", bullets=bullets)
    assert {c.node_id for c in cards if c.node_id} == {"s2.e1.b2"}


# ------------------------------------------------------------------ the call


@sync
async def test_the_claim_map_call_uses_the_plan_role_and_the_guard_decides() -> None:
    reqs = [req("q_1", "Kubernetes", skills=["Kubernetes"])]
    port = FakeModelPort([ClaimMapOutput(items=[claim("q_1", "met", ["f_3"])])])
    got = await claim_map(port, reqs, FACTS, [SavedAnswer("skill:docker", True)], run=RunCtx())
    assert got.items[0].state == "gap"  # the model said met; Docker is not Kubernetes
    call = port.calls[0]
    assert call.role == "plan"
    assert call.prompt.name == "claim_map"
    assert "[q_1] must · skill · Kubernetes" in call.inputs["requirements"]
    assert "[f_3] skill_use: Basic Docker" in call.inputs["facts"]
    assert call.inputs["answers"] == "skill:docker = yes"


def test_the_rendering_is_compact_and_labelled() -> None:
    assert render_answers([]) == "(none)"
    assert render_answers([SavedAnswer("skill:rust", None)]) == "skill:rust = skipped"
    assert render_facts(FACTS[:1]).startswith("[f_1] role: Full Stack")
    text = render_requirements([req("q_9", "Python", skills=["Python"], years=3)])
    assert "terms: Python" in text
    assert "3+ years" in text


def test_answers_settle_confirm_items_yes_meets_no_and_skip_gap() -> None:
    from shortlist.tailor.claim_map import apply_answers

    reqs = [req("q_1", "Kubernetes", skills=["Kubernetes"]), req("q_2", "Rust", skills=["Rust"]),
            req("q_3", "Go", skills=["Go"])]  # fmt: skip
    items = guard_claims(reqs, FACTS, [
        claim("q_1", "confirm", ["f_3"], match="adjacent"),
        claim("q_2", "confirm", ["f_3"], match="adjacent"),
        claim("q_3", "confirm", ["f_3"], match="adjacent"),
    ], []).items  # fmt: skip
    answers = {
        "skill:kubernetes": SavedAnswer("skill:kubernetes", True),
        "skill:rust": SavedAnswer("skill:rust", None),  # skipped
        "skill:go": SavedAnswer("skill:go", False),
    }
    got = apply_answers(reqs, items, answers, {"skill:kubernetes": "x_1"})
    assert (got[0].state, got[0].fact_ids) == ("met", ["f_3", "x_1"])  # cites the answer's fact
    assert got[1].state == "gap"  # a skip is "do not claim"
    assert got[2].state == "gap"
    assert apply_answers(reqs, items, {}, {})[0].state == "confirm"  # unanswered: unchanged


# ---- audit round: yes answers can't show years, saved answers are typed, years round down


def test_a_yes_to_a_side_project_does_not_meet_a_years_requirement() -> None:
    req = Requirement(id="q_1", text="5+ years of Kubernetes", priority="must", kind="skill",
                      skills=["Kubernetes"], years=5)  # fmt: skip
    item = ClaimItem(
        requirement_id="q_1", state="confirm", match="adjacent", fact_ids=[], rationale="r"
    )
    answers = {"skill:kubernetes": SavedAnswer("skill:kubernetes", True, "q")}
    out = apply_answers([req], [item], answers, {"skill:kubernetes": "x1"})
    assert out[0].state == "gap"
    plain = req.model_copy(update={"years": None, "text": "Kubernetes"})
    assert apply_answers([plain], [item], answers, {"skill:kubernetes": "x1"})[0].state == "met"


def test_a_typed_answer_that_is_not_a_yes_makes_no_skill_fact() -> None:
    card = Card(id="c", type="yes_no", question="Have you used Go?", why="", key="skill:go")
    assert answer_fact(card, "no", fact_id="x1", answer_id="a") is None
    assert answer_fact(card, 0, fact_id="x1", answer_id="a") is None
    assert answer_fact(card, True, fact_id="x1", answer_id="a") is not None


def test_months_count_so_a_december_start_is_not_three_years_in_january() -> None:
    fact = Fact(id="f_1", kind="role", text="x", source="resume", period="Dec 2023 - Present")
    assert years_covered([fact], 2026, 1) == 2
    assert years_covered([fact], 2026, 12) == 3
    year_only = fact.model_copy(update={"period": "2022 - 2025"})
    assert years_covered([year_only], 2026) == 2  # two years and a month at most, never three


def test_the_suggestion_box_note_counts_as_a_yes_unless_it_says_otherwise() -> None:
    card = Card(id="c", type="yes_no", question="Have you used Go?", why="", key="skill:go")
    used = answer_fact(card, "built a CLI in Go for a course project", fact_id="x1", answer_id="a")
    assert used is not None
    assert used.skills == ["go"]
    assert used.node_id is None  # not tied to any job
    for lacks in ("I'm still learning Go", "not really", "I want to learn it"):
        assert answer_fact(card, lacks, fact_id="x1", answer_id="a") is None
    req = Requirement(id="q_1", text="Go", priority="must", kind="skill", terms=["Go"],
                      skills=["Go"], years=None)  # fmt: skip
    item = ClaimItem(requirement_id="q_1", state="confirm", match="adjacent", fact_ids=[],
                     rationale="r")  # fmt: skip
    yes = {"skill:go": SavedAnswer("skill:go", "built a CLI in Go for a course", "q")}
    assert apply_answers([req], [item], yes, {"skill:go": "x1"})[0].state == "met"
    no = {"skill:go": SavedAnswer("skill:go", "still learning it", "q")}
    assert apply_answers([req], [item], no, {})[0].state == "gap"


def test_a_note_that_denies_or_names_another_skill_is_never_a_yes() -> None:
    from shortlist.tailor.facts import is_yes

    notes = ["dont have any experience with Go", "havent used Go", "cannot say I know Go", "nope",
             "nah", "n/a", "no", "used Nomad instead of Go", "Go is new to me", "I wish I knew Go",
             "used Docker Compose", "Go" + chr(0x2019) + "m a beginner"]  # fmt: skip
    for note in notes:
        assert not is_yes(note, "skill:go"), note
    assert is_yes("shipped a CLI in Go for a course", "skill:go")
    assert is_yes(True, "skill:go")
    assert not is_yes("shipped a CLI in Go", "")  # a note needs to know its card


def test_professional_use_needs_a_resume_fact_not_a_card_answer() -> None:
    reqs = [req("q_1", "Professional experience with Go", skills=["Go"])]
    answer = fact("x_1", "Have you used Go? yes", skills=["Go"], source="answer",
                  kind="skill_use")  # fmt: skip
    got = guard_claims(reqs, [answer], [claim("q_1", "met", ["x_1"])], [], this_year=YEAR)
    assert got.items[0].state == "gap"


# ------------------------------------------------------------------ number answers


METRIC = Card(id="c1", type="number", question="Can you add a number to this?", why="w",
              key="metric:r1:n1", node_id="n1", context="Built the billing service")  # fmt: skip


def test_a_number_answer_must_be_positive_sane_and_have_a_unit() -> None:
    teams = METRIC.model_copy(update={"unit": "teams"})
    made = answer_fact(teams, 12, fact_id="x1", answer_id="a")
    assert made is not None
    assert made.text.endswith(": 12 teams")
    for bad in (-12, 0, float("nan"), float("inf"), 1e12):
        assert answer_fact(teams, bad, fact_id="x1", answer_id="a") is None
    assert answer_fact(METRIC, 12, fact_id="x1", answer_id="a") is None  # 12 what? never guess


def test_a_metric_note_is_the_users_own_words_and_keeps_its_numbers() -> None:
    made = answer_fact(METRIC, "about 12 teams", fact_id="x1", answer_id="a")
    assert made is not None
    assert made.kind == "metric"
    assert made.numbers == ["12"]
    assert made.text == 'About "Built the billing service": about 12 teams'
    # free text with no number still goes to the writer as the user's words (the user's choice)
    words = answer_fact(METRIC, "it was used by the whole company", fact_id="x2", answer_id="a")
    assert words is not None
    assert words.kind == "other"
    assert words.numbers == []
    for nothing in ("not measured", "no idea", "-5 percent", "   "):
        assert answer_fact(METRIC, nothing, fact_id="x3", answer_id="a") is None


def test_the_answer_fact_never_carries_the_display_wording() -> None:
    worded = METRIC.model_copy(
        update={"question": "How many of the 5 Kubernetes teams used it?", "unit": "teams"}
    )
    made = answer_fact(worded, 12, fact_id="x1", answer_id="a")
    assert made is not None
    assert "5" not in made.text
    assert "Kubernetes" not in made.text
    assert made.numbers == ["12"]


def test_an_inflated_number_from_a_note_fails_the_number_check() -> None:
    from shortlist.tailor.checks import number_problem

    made = answer_fact(METRIC, "about 12 teams", fact_id="x1", answer_id="a")
    assert made is not None
    assert number_problem("Built the billing service used by 12 teams", [made]) is None
    assert number_problem("Built the billing service used by 15 teams", [made]) is not None

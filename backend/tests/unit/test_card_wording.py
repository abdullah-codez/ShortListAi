"""Card wording (D-78): the model words metric and ownership questions; code keeps its own wording
whenever the model's breaks a rule, and the wording never reaches an answer's fact."""

from shortlist.llm.errors import ModelUnavailable
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import RunCtx
from shortlist.tailor.card_wording import CardWordingOutput, WordedCard, word_cards
from shortlist.tailor.facts import answer_fact
from shortlist.tailor.types import Card
from tests.aio import sync

METRIC = Card(id="c1", type="number", question="Can you add a number to this?", why="w",
              key="metric:r1:n1", node_id="n1",
              context="Built the billing service in FastAPI")  # fmt: skip
OWN = Card(id="c2", type="short_text", question="What was your own part in this?", why="w",
           key="own:r1:n2", node_id="n2",
           context="Helped move the reports to the cloud")  # fmt: skip
SKILL = Card(id="c3", type="yes_no", question="Have you used Go, even in a side project?",
             why="w", key="skill:go")  # fmt: skip
RUN = RunCtx()


def worded(key: str, question: str, hint: str | None = None, unit: str | None = None) -> WordedCard:
    return WordedCard(card_key=key, question=question, hint=hint, unit=unit)


@sync
async def test_good_wording_replaces_the_code_wording_on_metric_and_ownership_cards() -> None:
    port = FakeModelPort([CardWordingOutput(items=[
        worded("metric:r1:n1", "Roughly how many customers did the billing service handle?",
               "For example: customers per month.", "users"),
        worded("own:r1:n2", "Which parts of the move did you do yourself?"),
        worded("skill:go", "Ever used Go?"),  # not the model's to word: ignored
    ])])  # fmt: skip
    cards = await word_cards(port, [METRIC, OWN, SKILL], run=RUN)
    assert [c.key for c in cards] == ["metric:r1:n1", "own:r1:n2", "skill:go"]
    assert cards[0].question.startswith("Roughly how many customers")
    assert (cards[0].hint, cards[0].unit) == ("For example: customers per month.", "users")
    assert cards[1].question == "Which parts of the move did you do yourself?"
    assert cards[2] == SKILL
    assert [c.role for c in port.calls] == ["plan"]
    assert "bullet: Built the billing service in FastAPI" in port.calls[0].inputs["cards"]


@sync
async def test_wording_with_a_digit_a_new_tool_or_a_bad_unit_is_refused() -> None:
    port = FakeModelPort([CardWordingOutput(items=[
        worded("metric:r1:n1", "Did it serve more than 5 teams?"),
        worded("own:r1:n2", "Did you set up the Kubernetes cluster yourself?"),
    ])])  # fmt: skip
    cards = await word_cards(port, [METRIC, OWN], run=RUN)
    assert cards == [METRIC, OWN]
    port = FakeModelPort([CardWordingOutput(items=[
        worded("metric:r1:n1", "How many customers used it?", unit="stars"),
    ])])  # fmt: skip
    assert await word_cards(port, [METRIC], run=RUN) == [METRIC]


@sync
async def test_a_model_failure_keeps_the_code_wording_and_no_call_without_bullet_cards() -> None:
    port = FakeModelPort([ModelUnavailable("down")])
    assert await word_cards(port, [METRIC], run=RUN) == [METRIC]
    idle = FakeModelPort([])
    assert await word_cards(idle, [SKILL], run=RUN) == [SKILL]
    assert idle.calls == []


def test_the_answer_fact_is_built_from_the_bullet_not_the_wording() -> None:
    card = METRIC.model_copy(update={"question": "How many customers did it handle?",
                                     "unit": "users"})  # fmt: skip
    made = answer_fact(card, 300, fact_id="x1", answer_id="a")
    assert made is not None
    assert made.text == 'About "Built the billing service in FastAPI": 300 users'
    dollars = answer_fact(card.model_copy(update={"unit": "$"}), 40, fact_id="x2", answer_id="a")
    assert dollars is not None
    assert dollars.numbers == ["$40"]

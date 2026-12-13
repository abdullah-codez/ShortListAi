"""Card answers (API.md → Tailor runs): the API refuses a wrong-shaped answer, and a saved typed
note on a metric card is rebuilt as a metric answer."""

import math

import pytest

from shortlist.api.errors import ApiError
from shortlist.api.routes.tailor import _checked
from shortlist.tailor.claim_map import SavedAnswer
from shortlist.tailor.runner import _answer_card, answers_to_facts

NUMBER = {"id": "c1", "type": "number", "unit": "users"}
BARE = {"id": "c3", "type": "number", "unit": None}
YES_NO = {"id": "c2", "type": "yes_no"}


def test_a_number_card_takes_a_positive_number_or_a_note() -> None:
    assert _checked(NUMBER, 12) == 12
    assert _checked(NUMBER, 40.0) == 40
    assert _checked(NUMBER, "about 12 teams") == "about 12 teams"
    assert _checked(NUMBER, None) is None  # a skip


@pytest.mark.parametrize("bad", [-12, 0, math.nan, math.inf, 1e12, True, "", "-12", " - 5 users"])
def test_a_number_card_refuses_negative_absurd_or_empty_answers(bad: object) -> None:
    with pytest.raises(ApiError):
        _checked(NUMBER, bad)  # type: ignore[arg-type]


def test_a_number_card_without_a_unit_takes_only_a_note() -> None:
    assert _checked(BARE, "40 users") == "40 users"
    with pytest.raises(ApiError):
        _checked(BARE, 40)  # 40%? 40 users? never guess


def test_a_yes_no_card_still_takes_a_bool_or_a_note_but_not_a_number() -> None:
    assert _checked(YES_NO, True) is True
    assert _checked(YES_NO, "used it in a course") == "used it in a course"
    with pytest.raises(ApiError):
        _checked(YES_NO, 5)
    with pytest.raises(ApiError):
        _checked(YES_NO, "x" * 301)


def test_a_saved_metric_note_is_rebuilt_as_a_metric_answer() -> None:
    saved = SavedAnswer("metric:r1:n1", "about 12 teams", 'About "Built the billing service":')
    card = _answer_card(saved)
    assert card.type == "number"
    (made,) = answers_to_facts([saved], prefix="x")
    assert made.kind == "metric"
    assert made.numbers == ["12"]
    assert made.text == 'About "Built the billing service": about 12 teams'


PICKER = {"id": "kw", "type": "keywords", "options": [{"term": "Docker"}, {"term": "AWS"}]}


def test_the_keyword_picker_takes_only_terms_it_offered_in_its_own_spelling() -> None:
    assert _checked(PICKER, ["docker", "AWS", "Docker"]) == ["Docker", "AWS"]
    assert _checked(PICKER, None) is None
    for bad in (["Rust"], "Docker", True):
        with pytest.raises(ApiError):
            _checked(PICKER, bad)  # type: ignore[arg-type]


def test_a_list_never_answers_another_card() -> None:
    with pytest.raises(ApiError):
        _checked(YES_NO, ["Docker"])

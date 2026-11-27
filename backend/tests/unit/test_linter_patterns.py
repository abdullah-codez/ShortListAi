"""rules/linter.py raw patterns: rules B2-B5 and v1 fixes F15, F16."""

import pytest

from shortlist.rules.linter import (
    BUZZWORD_VERB,
    FILLER,
    PRONOUN,
    WEAK_OPENER,
    DateRange,
    is_current,
    split_date_range,
)

EN_DASH, EM_DASH, RSQUO = chr(0x2013), chr(0x2014), chr(0x2019)


@pytest.mark.parametrize(
    "text",
    ["I built a parser", "We shipped it", "Led my team", "Owned our API", "Helped us",
     "I'm proud", f"I{RSQUO}ve led", "Me and Bob", "We've cut costs", f"We{RSQUO}re hiring",
     "We'll ship", "Did it myself", "Wrote ours", "Taught ourselves", "That one is mine"],
)  # fmt: skip
def test_b2_pronouns_are_found(text: str) -> None:
    assert PRONOUN.search(text)


@pytest.mark.parametrize(
    "text",
    ["Optimized I/O throughput", "Tuned MySQL", "Grew US revenue", "Designed I-beam mounts",
     "ME degree", "Used Redis", "Acme Corp", "Myriad options", "Mesh network", "I.B.M. tools"],
)  # fmt: skip
def test_f15_tokens_that_are_not_pronouns(text: str) -> None:
    assert PRONOUN.search(text) is None


@pytest.mark.parametrize(
    ("text", "found"),
    [("Helped build X", True), ("Worked  on Y", True), ("responsible for Z", True),
     ("Ran the migration", True), ("Built a help desk", False), ("Ranked first", False),
     ("Learned Rust", True), ("Led learning sessions", False), ("Helps onboard", True),
     ("Assists the team", True), ("Works on X", True), ("Runs the build", True),
     ("Codes features", True), ("Learns fast", True), ("Helping users", True),
     ("Running tests", True), ("Runtime tuning", False), ("Codified rules", False)],
)  # fmt: skip
def test_b3_weak_openers(text: str, found: bool) -> None:
    assert bool(WEAK_OPENER.search(text)) is found


@pytest.mark.parametrize(
    ("text", "found"),
    [("Utilized Kafka", True), ("leveraging caches", True), ("Orchestrated releases", True),
     ("Spearheads hiring", True), ("utilised Excel", True),
     ("Ran Kubernetes orchestration", False), ("Reduced leverage ratio", True)],
)  # fmt: skip
def test_b4_buzzword_verbs(text: str, found: bool) -> None:
    assert bool(BUZZWORD_VERB.search(text)) is found


@pytest.mark.parametrize(
    ("text", "found"),
    [("Successfully migrated", True), ("built cutting-edge tools", True),
     ("seamlessly integrated", True), ("unsuccessfully retried", False),
     ("Passionate engineer", True), ("Built X", False), ("cutting edge models", True),
     ("passionately argued", True), ("seamless rollout", True)],
)  # fmt: skip
def test_b5_filler(text: str, found: bool) -> None:
    assert bool(FILLER.search(text)) is found


@pytest.mark.parametrize("single", ["06-2022", "2022-06", "6/2022", "Jan 2020", "2021", "May"])
def test_f16_single_dates_are_not_ranges(single: str) -> None:
    assert split_date_range(single) is None


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("May 2021 - Jul 2022", "May 2021", "Jul 2022"),
        (f"Jun. 2020 {EN_DASH} Present", "Jun. 2020", "Present"),
        ("Sept 2019 -- Present", "Sept 2019", "Present"),
        (f"2019{EM_DASH}2021", "2019", "2021"),
        ("06-2020 - 07-2021", "06-2020", "07-2021"),
        ("2020-06 to 2021-07", "2020-06", "2021-07"),
        ("Aug. 3, 2018 - Current", "Aug. 3, 2018", "Current"),
    ],
)
def test_f16_ranges_split(text: str, start: str, end: str) -> None:
    assert split_date_range(text) == DateRange(start, end)


@pytest.mark.parametrize("month", ["May", "Jun", "Jul", "June", "July", "Jun.", "Jul."])
def test_f16_may_june_july_are_months(month: str) -> None:
    assert split_date_range(f"{month} 2020 - {month} 2021") is not None


@pytest.mark.parametrize(
    ("dates", "current"),
    [("Aug 2021 - Present", True), (f"2022 {EN_DASH} Now", True), ("Jan 2020 - ongoing", True),
     ("May 2020 - Jul 2021", False), ("2019", False)],
)  # fmt: skip
def test_is_current(dates: str, current: bool) -> None:
    assert is_current(dates) is current

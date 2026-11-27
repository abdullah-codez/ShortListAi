"""rules/canon.py: v1 fixes F17, F5, F14; strict vs loose matching (D-44); spellings (B8, S4)."""

import pytest

from shortlist.rules.canon import (
    CANONICAL_TERMS,
    Context,
    canonical_skills,
    find_mentions,
    find_terms,
    mentions,
    skills_row_display,
    spelling_issues,
    supports,
)


@pytest.mark.parametrize(
    ("text", "term", "expected"),
    [
        ("Experience with C++ and Rust", "C++", True),
        ("Strong C# skills", "C#", True),
        ("C++ required", "C", False),  # "C" is not inside "C++"
        ("Summer intern at Acme", "intern", True),
        ("Built internal tools", "intern", False),  # F17
        ("Showed leadership", "lead", False),  # F17
        ("Google Cloud Platform", "Go", False),  # F5
        ("Built services in Go.", "Go", False),  # ordinary word: needs a skills row or card
        ("CI/CD pipelines", "CI/CD", True),
        ("Node.js, Express", "Node.js", True),
        ("Built in Node", "Node.js", False),
        ("Machine   learning", "machine learning", True),
        ("Python-based tooling", "Python", True),
        ("used golang daily", "Go", True),  # an unambiguous spelling still counts
    ],
)
def test_f17_symbol_aware_boundaries(text: str, term: str, expected: bool) -> None:
    assert supports(text, term, context="prose") is expected


@pytest.mark.parametrize("term", ["", "   "])
def test_empty_terms_fail_loudly(term: str) -> None:
    with pytest.raises(ValueError, match="empty term"):
        supports("Python, SQL", term, context="skills")
    with pytest.raises(ValueError, match="empty term"):
        mentions("Python, SQL", term)


@pytest.mark.parametrize(
    ("text", "term"),
    [
        ("Prepared samples in a flask", "Flask"),
        ("Teams go faster", "Go"),
        ("Removed rust from castings", "Rust"),
        ("Taught a spark of curiosity", "Spark"),
        ("Worked with Julia's team", "Julia"),
        ("Teaching Assistant, Spring 2022", "Spring"),
        ("Head Chef at a bistro", "Chef"),
        ("Rust-proofed castings", "Rust"),
        ("Removed rust from castings", "rust"),  # a lower-case id is still an ordinary word
        ("Built APIs in Flask", "Flask"),  # needs a skills row, tech list or card
        ("Shipped it on time", "IT"),
        ("Pipetted 50 ml aliquots", "ML"),
        ("Wrote drivers in C", "C"),
    ],
)
def test_strict_ordinary_words_and_single_letters_do_not_support_in_prose(
    text: str, term: str
) -> None:
    assert supports(text, term, context="prose") is False


def test_strict_short_acronyms_need_exact_case_in_prose() -> None:
    assert supports("Led IT support", "IT", context="prose") is True
    assert supports("Built ML pipelines", "ML", context="prose") is True
    assert supports("Built ML pipelines", "ml", context="prose") is True  # id case doesn't matter


def test_ordinary_word_skills_count_in_skills_rows() -> None:
    assert supports("Flask, Django", "Flask", context="skills") is True
    assert supports("Rust, Go", "Rust", context="skills") is True


@pytest.mark.parametrize(
    ("row", "term", "expected"),
    [
        ("C, C++, Python", "C", True),
        ("R, SQL", "R", True),
        ("C/C++", "C", True),
        ("go, docker", "Go", True),  # a skills-row item is a skill name, whatever its case
        ("Objective-C, Swift", "C", False),
        ("Go-to-market strategy", "Go", False),
        ("R&D, Excel", "R", False),
        ("Languages: C | Go", "Go", True),
    ],
)
def test_skills_rows_match_short_terms_as_whole_tokens(row: str, term: str, expected: bool) -> None:
    assert supports(row, term, context="skills") is expected


def test_loose_mentions_fail_closed() -> None:
    assert mentions("Wrote drivers in C", "C") is True  # verifier must see this
    assert mentions("Built C-based drivers", "C") is True
    assert mentions("Wrote Go-based services", "Go") is True
    assert mentions("teams go faster", "Go") is True
    assert mentions("ported to golang", "Go") is True
    assert mentions("Built internal tools", "intern") is False  # F17 still holds
    assert mentions("Google Cloud", "Go") is False  # F5 still holds
    assert find_mentions("Used flask and C", ["Flask", "C", "Docker"]) == ["Flask", "C"]


def test_f17_find_terms_never_invents_keywords() -> None:
    assert find_terms("We value curiosity.", CANONICAL_TERMS, context="prose") == []
    found = find_terms("Docker and Python, some SQL", ["Python", "SQL", "Docker"], context="prose")
    assert found == ["Python", "SQL", "Docker"]  # vocabulary order


def _suggestions(text: str, context: Context = "prose") -> list[tuple[str, str]]:
    return [(i.found, i.suggestion) for i in spelling_issues(text, context=context)]


def test_b8_variants_are_flagged_everywhere() -> None:
    assert _suggestions("Built with React.js, NodeJS and Golang") == [
        ("React.js", "React"),
        ("NodeJS", "Node.js"),
        ("Golang", "Go"),
    ]
    assert _suggestions("Wrote C/C++ and HTML/CSS") == [
        ("C/C++", "C, C++"),
        ("HTML/CSS", "HTML, CSS"),
    ]
    assert _suggestions("Used Postgresql and redis") == [
        ("Postgresql", "PostgreSQL"),
        ("redis", "Redis"),
    ]


def test_b8_correct_text_has_no_issues() -> None:
    assert _suggestions("Built APIs in Python with FastAPI, pandas and PostgreSQL") == []


def test_case_only_differences_on_ordinary_words_are_not_flagged_in_prose() -> None:
    assert _suggestions("Teams go faster; react quickly") == []
    assert _suggestions("go, react", context="skills") == [("go", "Go"), ("react", "React")]


def test_f14_github_is_never_rewritten_in_prose() -> None:
    assert _suggestions("Set up GitHub Actions; code at github.com/jane") == []


def test_d10_github_gitlab_and_git_are_different_skills() -> None:
    ids = {canonical_skills("GitHub"), canonical_skills("GitLab"), canonical_skills("Git")}
    assert len(ids) == 3


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("react.js", ("React",)),
        ("python", ("Python",)),
        ("C/C++", ("C", "C++")),
        ("Kubernetes", ("Kubernetes",)),
        ("Some Internal Tool", ("Some Internal Tool",)),
        ("  Docker ", ("Docker",)),
        ("GitHub", ("GitHub",)),  # identity is not rewritten by S4
        ("", ()),
    ],
)
def test_canonical_skills(token: str, expected: tuple[str, ...]) -> None:
    assert canonical_skills(token) == expected


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("GitHub", ("Git",)),  # S4
        ("gitlab", ("Git",)),  # S4
        ("GitHub Actions", ("GitHub Actions",)),  # F14: whole token only
        ("html/css", ("HTML", "CSS")),
    ],
)
def test_skills_row_display(token: str, expected: tuple[str, ...]) -> None:
    assert skills_row_display(token) == expected


@pytest.mark.xfail(strict=True, reason="O-12: prose support outside a reviewed vocabulary")
@pytest.mark.parametrize(
    ("text", "term"),
    [("Fluent in Spanish", "Fluent"), ("Worked on the assembly line", "Assembly"),
     ("Computed angular velocity", "Angular")],
)  # fmt: skip
def test_o12_ambiguous_terms_outside_the_denylist(text: str, term: str) -> None:
    assert supports(text, term, context="prose") is False


def test_short_non_canonical_ids_fail_closed_in_prose() -> None:
    assert supports("It reduced latency", "It", context="prose") is False
    assert supports("Built Qt apps", "Qt", context="prose") is False  # needs a skills row
    assert supports("Qt, C++", "Qt", context="skills") is True

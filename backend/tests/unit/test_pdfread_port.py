"""replica/pdfread.py ports: v1 fixes F10 and F8, and coursework mapping D-40."""

import pytest

from shortlist.docmodel.kinds import SECTION_TYPES
from shortlist.replica.pdfread import (
    HEADING_SYNONYMS,
    fix_broken_ligatures,
    normalize_heading,
    section_type_for_heading,
)

EM_DASH = chr(0x2014)


@pytest.mark.parametrize(
    ("broken", "fixed"),
    [
        ("V oice AI", "Voice AI"),
        ("T ools and P ython", "Tools and Python"),
        ("W orked with Y aml", "Worked with Yaml"),
    ],
)
def test_kerning_splits_are_rejoined(broken: str, fixed: str) -> None:
    assert fix_broken_ligatures(broken) == fixed


@pytest.mark.parametrize(
    "text",
    [
        "C Python",  # C isn't a kerning capital
        "John F Kennedy",  # continuation is capitalised
        "Plan B for growth",
        "Type T is",  # stop-word continuation
        "Vitamin C and D",
        "R programming",
        "Plan P for",
        "A V a",  # one-letter continuation
    ],
)
def test_f10_real_text_is_never_glued(text: str) -> None:
    assert fix_broken_ligatures(text) == text


@pytest.mark.parametrize(
    ("heading", "section_type"),
    [
        ("VOLUNTEER WORK", "leadership"),
        ("Volunteer Experience", "experience"),
        ("Research Experience", "experience"),
        ("Internships", "experience"),
        ("INTERESTS", "custom"),
        ("Hobbies & Interests", "custom"),
        ("Open Source Contributions", "custom"),
        ("Military Service", "custom"),
    ],
)
def test_f8_extra_headings_get_a_section_type(heading: str, section_type: str) -> None:
    assert section_type_for_heading(heading) == section_type


@pytest.mark.parametrize(
    "heading", ["Relevant Coursework", "COURSEWORK", "Courses", "Academic Coursework"]
)
def test_d40_coursework_is_custom(heading: str) -> None:
    assert section_type_for_heading(heading) == "custom"


@pytest.mark.parametrize(
    ("heading", "section_type"),
    [
        ("EXPERIENCE", "experience"),
        ("Technical Skills:", "skills"),
        ("1. Education", "education"),
        ("## Projects", "projects"),
        ("Honors and Awards", "awards"),
        ("Honors & Awards", "awards"),
        ("Honors  &  Awards", "awards"),
        (f"Publications {EM_DASH}{EM_DASH}", "publications"),
        ("Professional Summary ___", "summary"),
        ("Licenses & Certifications", "certifications"),
    ],
)
def test_heading_decoration_and_ampersands_are_normalised(heading: str, section_type: str) -> None:
    assert section_type_for_heading(heading) == section_type


def test_unknown_headings_are_left_to_layout() -> None:
    assert section_type_for_heading("Things I Built On Weekends") is None
    assert section_type_for_heading("") is None


def test_table_values_are_real_section_types_and_keys_are_normalised() -> None:
    assert set(HEADING_SYNONYMS.values()) <= SECTION_TYPES
    assert all(normalize_heading(k) == k for k in HEADING_SYNONYMS)


@pytest.mark.xfail(
    strict=True,
    reason="text alone can't tell these from kerning splits; M1-T6 uses the PageModel x-gap",
)
@pytest.mark.parametrize("text", ["T cells", "Model T engine", "P values", "Y axis", "V neck"])
def test_f10_known_limit_of_the_text_only_rule(text: str) -> None:
    assert fix_broken_ligatures(text) == text

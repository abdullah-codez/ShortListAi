"""Closed vocabularies of the content tree (docs/DOCUMENT_MODEL.md → Kinds and fields)."""

from typing import Literal, get_args

SectionType = Literal[
    "experience",
    "education",
    "projects",
    "skills",
    "summary",
    "certifications",
    "awards",
    "publications",
    "leadership",
    "custom",
]

SECTION_TYPES: frozenset[str] = frozenset(get_args(SectionType))

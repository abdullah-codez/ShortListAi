# Ported from v1 backend/agents/agent1_parser.py@v1-final
"""PDF reading helpers (docs/REPLICA_ENGINE.md §1).

This module holds the pieces ported from v1 `agents/agent1_parser.py` in M0-T3. M1-T6 builds
`PageModel` around them. Ported fixes (docs/MIGRATION_FROM_V1.md):

- F10: `fix_broken_ligatures` repairs only kerning splits ("V oice" → "Voice"). It no longer
  glues real text ("C Python", "John F Kennedy", "Plan B for").
- F8: headings outside the main section types (Volunteer Work, Interests, …) still get a section
  type and are never merged into the previous section.

The F9 test (short list items such as "Chess" survive) lands with line extraction in M1-T6
(D-42).
"""

import re
from collections.abc import Mapping

from shortlist.docmodel.kinds import SectionType

# Short standalone words that legitimately follow a single capital letter
# ("Plan B for growth", "Vitamin C and", "Type T is"). They are never glued on.
_LIGATURE_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "in",
        "into", "is", "it", "of", "on", "or", "over", "the", "to", "via", "was",
        "were", "with", "vs", "plus", "then", "than", "that", "this", "using",
    }
)  # fmt: skip
# Kerning splits happen after capitals with a large overhang, and the continuation is lowercase.
_KERNING_SPLIT = re.compile(r"(?<![\w.])([FLPTVWY]) ([a-z]{2,})\b")


def fix_broken_ligatures(text: str) -> str:
    """Rejoin words that PDF kerning split after a capital ("T ools" → "Tools")."""

    def join(m: re.Match[str]) -> str:
        if m.group(2) in _LIGATURE_STOPWORDS:
            return m.group(0)
        return m.group(1) + m.group(2)

    return _KERNING_SPLIT.sub(join, text)


_SYNONYMS: Mapping[SectionType, tuple[str, ...]] = {
    "summary": (
        "summary", "executive summary", "professional summary", "objective", "about me",
        "profile", "personal profile",
    ),
    "skills": (
        "skills", "technical skills", "technical strengths", "skills & abilities",
        "technical competencies", "core competencies", "technologies", "skills & development",
        "technical expertise", "technical proficiencies", "tools & technologies",
        "languages & technologies",
    ),
    "experience": (
        "experience", "experiences", "work experience", "work experiences", "employment history",
        "work history", "professional experience", "professional experiences",
        "volunteering experience", "volunteer experience", "relevant experience",
        "career history", "professional background", "research experience", "internships",
        "internship experience", "industry experience",
    ),
    "projects": (
        "projects", "personal projects", "technical projects", "key projects",
        "academic projects", "selected projects",
    ),
    "education": (
        "education", "academic background", "education & training", "academic qualifications",
        "qualifications", "educational background",
    ),
    "certifications": (
        "certifications", "licenses & certifications", "certificates", "accreditations",
        "courses & certifications",
    ),
    "publications": (
        "publications", "selected publications", "papers", "research papers",
        "conference proceedings", "journal publications", "patents", "patents & publications",
    ),
    "awards": (
        "awards", "honors", "honors & awards", "awards & achievements", "selected achievements",
        "achievements", "accolades", "scholarships", "awards & honors",
    ),
    "leadership": (
        "leadership", "volunteering", "volunteer work", "volunteer",
        "leadership & volunteering", "volunteering & leadership", "extracurricular",
        "extracurricular activities", "leadership & interpersonal skills",
        "community involvement", "activities",
    ),
    "custom": (
        # v1's custom-section headings (F8).
        "interests", "hobbies", "hobbies & interests", "interests & hobbies",
        "languages spoken", "spoken languages", "additional information", "references",
        "research", "research interests", "talks", "speaking", "presentations", "conferences",
        "memberships", "professional memberships", "affiliations", "professional affiliations",
        "open source", "open source contributions", "teaching", "teaching experience",
        "military service", "training", "workshops",
        # Coursework has no section type of its own (D-40).
        "relevant coursework", "coursework", "relevant courses", "courses",
        "academic coursework",
    ),
}  # fmt: skip

_DASHES = chr(0x2014) + chr(0x2013)  # em dash, en dash
_TRAILING_DECORATION = re.compile(rf"[\s_{_DASHES}\-=~*#:]+$")
_LEADING_NUMBERING = re.compile(r"^(?:#+\s*|\d+[.)]\s*)")
_SPACES = re.compile(r"\s+")


def normalize_heading(text: str) -> str:
    """Lowercase a heading and strip decoration, numbering and `&`/`and` differences."""
    cleaned = _TRAILING_DECORATION.sub("", text.strip())
    cleaned = _LEADING_NUMBERING.sub("", cleaned).strip().lower()
    cleaned = cleaned.replace("&", " and ")
    return _SPACES.sub(" ", cleaned).strip()


def _build_table() -> dict[str, SectionType]:
    table: dict[str, SectionType] = {}
    for section_type, headings in _SYNONYMS.items():
        for heading in headings:
            key = normalize_heading(heading)
            if key in table:
                raise ValueError(f"heading {heading!r} listed under two section types")
            table[key] = section_type
    return table


HEADING_SYNONYMS: Mapping[str, SectionType] = _build_table()


def section_type_for_heading(text: str) -> SectionType | None:
    """The section type a heading names, or None when the table doesn't know it.

    None doesn't mean "not a heading": layout features decide that (REPLICA_ENGINE.md §3), and
    an unknown heading becomes a `custom` section with its text kept as written.
    """
    return HEADING_SYNONYMS.get(normalize_heading(text))

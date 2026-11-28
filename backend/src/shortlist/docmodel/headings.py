"""Section-heading synonyms (docs/REPLICA_ENGINE.md §3, F8, D-40): which section type a
heading names. Shared by the replica engine and Tier A adapters' extractors (D-58), so it lives
in `docmodel`. Ported from v1 `agents/agent1_parser.py` in M0-T3.
"""

import re
from collections.abc import Mapping

from shortlist.docmodel.kinds import SectionType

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
# bullet, triangle bullet, black/white squares and circles, right-pointing pointers
_BULLETS = "".join(chr(c) for c in (0x2022, 0x2023, 0x25AA, 0x25A0, 0x25A1, 0x25CF, 0x25CB,
                                    0x25BA, 0x25B8, 0x27A4, 0x2219, 0x00B7))  # fmt: skip
_TRAILING_DECORATION = re.compile(rf"[\s_{_DASHES}\-=~*#:]+$")
_LEADING_DECORATION = re.compile(rf"^[\s{_BULLETS}{_DASHES}\-*>]+")
_LEADING_NUMBERING = re.compile(r"^(?:#+\s*|\d+[.)]\s*|[ivxlc]+[.)]\s+|[IVXLC]+[.)]\s+)")
_CONTINUED = re.compile(r"\s*\((?:cont(?:inued|'d|\.)?|contd\.?)\)\s*$", re.I)
_SPACES = re.compile(r"\s+")
_WORD_BREAK = re.compile(r"\s{2,}")


def _unspace_letters(text: str) -> str:
    """ "E X P E R I E N C E" -> "EXPERIENCE"; words separated by wider gaps stay apart."""
    groups = _WORD_BREAK.split(text.strip())
    if all(len(tok) == 1 for g in groups for tok in g.split()) and len(text.split()) > 2:
        return " ".join("".join(g.split()) for g in groups)
    return text


def normalize_heading(text: str) -> str:
    """Lowercase a heading and strip decoration, numbering (including roman numerals), leading
    bullets or dashes, "(cont.)", letter-spacing and `&`/`and` differences."""
    cleaned = _unspace_letters(text)
    cleaned = _CONTINUED.sub("", cleaned)
    cleaned = _TRAILING_DECORATION.sub("", cleaned.strip())
    cleaned = _LEADING_DECORATION.sub("", cleaned)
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
# The same keys without spaces, for letter-spaced headings with no wider gap between words
# ("W O R K E X P E R I E N C E").
_COMPACT_SYNONYMS: Mapping[str, SectionType] = {
    k.replace(" ", ""): v for k, v in HEADING_SYNONYMS.items()
}


def section_type_for_heading(text: str) -> SectionType | None:
    """The section type a heading names, or None when the table doesn't know it.

    None doesn't mean "not a heading": layout features decide that (REPLICA_ENGINE.md §3), and
    an unknown heading becomes a `custom` section with its text kept as written.
    """
    key = normalize_heading(text)
    if key in HEADING_SYNONYMS:
        return HEADING_SYNONYMS[key]
    if " " not in key or all(len(t) == 1 for t in key.split()):
        return _COMPACT_SYNONYMS.get(key.replace(" ", ""))
    return None

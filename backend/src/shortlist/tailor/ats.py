"""ATS match score (D-85): how well the resume's visible text matches the job description, measured
the way an applicant tracking system's keyword search sees it. Deterministic code, no model.

Real ATSs (Workday, Greenhouse, Lever, iCIMS) parse the resume into text and let a recruiter
search and rank by the posting's keywords; they also need the standard sections and contact
details to parse. The score has two parts:

- **Keywords (80%).** Each requirement the JD analysis found, with its exact JD wording (`terms`,
  each one checked to occur in the posting, jd.py). It is matched when any of its terms appears
  verbatim in the resume's visible text (case-insensitive, symbol-aware). A requirement whose
  canonical skill is shown under another spelling ("Postgres" for "PostgreSQL") gets half credit:
  a person reads it as the same thing, a literal keyword search may not. Must-haves weigh 3,
  nice-to-haves 1. Requirements with no searchable terms ("strong communication") aren't
  keyword-checkable and are left out (counted in `unscored`).
- **Job title (10%, D-87, when the posting's title is known).** The posting's exact title appears
  in the visible text (title matches are among the strongest ATS ranking signals). Keywords are
  then 70%.
- **Parseability (20%).** An Experience, Education and Skills section under a recognisable
  heading, and an email and a phone number in the header: what parsers look for first.

The text is the document's visible text (hidden nodes don't count). The adapters print exactly
that text (the replica's coverage gate checks it, D-64), so it is what an ATS extracts from the PDF.
"""

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.models import ContentTree, Node
from shortlist.docmodel.text import tree_text
from shortlist.docmodel.tree import walk
from shortlist.rules import canon
from shortlist.tailor.jd import in_text
from shortlist.tailor.types import Requirement

WEIGHT = {"must": 3, "nice": 1}
CREDIT = {"exact": 1.0, "equivalent": 0.5, "missing": 0.0}
KEYWORD_SHARE = 0.8
TITLE_SHARE = 0.1  # taken from the keyword share when the posting's title is known
SECTIONS = {
    "experience": re.compile(r"experience|employment|work history|career", re.I),
    "education": re.compile(r"education|academic|qualifications", re.I),
    "skills": re.compile(r"skills|technologies|technical|competencies|tools", re.I),
}
SECTION_TYPES = {"experience": {"experience"}, "education": {"education"}, "skills": {"skills"}}
PHONE = re.compile(r"\d[\d\s().+-]{6,}\d")

Found = Literal["exact", "equivalent", "missing"]


class KeywordHit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requirement_id: str
    requirement: str  # the requirement as the JD analysis worded it (shown in the meter)
    priority: Literal["must", "nice"]
    terms: list[str]  # the JD's own wording
    found: Found
    matched: list[str]  # the terms that appear verbatim (what the preview highlights)


class AtsScore(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    score: int  # 0-100
    keyword_score: int | None  # 0-100; None when the JD gave nothing keyword-checkable
    parse_score: int  # 0-100
    must_found: int
    must_total: int
    nice_found: int
    nice_total: int
    unscored: int  # requirements with no searchable terms
    keywords: list[KeywordHit]
    sections: dict[str, bool]
    contact: dict[str, bool]
    title: str | None = None  # the posting's title (D-87), when known
    title_found: bool | None = None


def _found(req: Requirement, text: str) -> tuple[Found, list[str]]:
    matched = [t for t in req.terms if in_text(t, text)]
    if matched:
        return "exact", matched
    if any(_shows(text, skill) for skill in req.skills):
        return "equivalent", []
    return "missing", []


def _shows(text: str, skill: str) -> bool:
    """The strict matcher (a loose one would inflate the score)."""
    try:
        return canon.supports(text, skill, context="prose")
    except ValueError:  # a token the matcher refuses
        return False


def _sections(tree: ContentTree) -> dict[str, bool]:
    out = dict.fromkeys(SECTIONS, False)
    for top in tree.root.children:
        if top.kind != "section" or top.hidden:
            continue
        title, kind = top.fields.get("title", ""), top.fields.get("type", "")
        for name, pattern in SECTIONS.items():
            if kind in SECTION_TYPES[name] or pattern.search(title):
                out[name] = True
    return out


def _contact(tree: ContentTree) -> dict[str, bool]:
    contacts: list[Node] = [
        n for n in walk(tree.root) if n.kind == "contact" and not n.hidden
    ]  # fmt: skip
    email = any(
        c.fields.get("type") == "email" or "@" in c.fields.get("text", "") for c in contacts
    )
    phone = any(
        c.fields.get("type") == "phone" or PHONE.search(c.fields.get("text", "")) is not None
        for c in contacts
    )
    return {"email": email, "phone": phone}


def keyword_hits(text: str, reqs: Sequence[Requirement]) -> tuple[list[KeywordHit], int | None]:
    """Each keyword-checkable requirement against `text`, and the weighted keyword score."""
    hits: list[KeywordHit] = []
    earned = possible = 0.0
    for req in reqs:
        if not req.terms:
            continue
        found, matched = _found(req, text)
        hits.append(
            KeywordHit(
                requirement_id=req.id, requirement=req.text, priority=req.priority,
                terms=list(req.terms), found=found, matched=matched,
            )
        )  # fmt: skip
        earned += CREDIT[found] * WEIGHT[req.priority]
        possible += WEIGHT[req.priority]
    return hits, (round(100 * earned / possible) if possible else None)


def ats_score(tree: ContentTree, reqs: Sequence[Requirement], title: str | None = None) -> AtsScore:
    text = tree_text(tree, include_hidden=False)
    hits, keyword = keyword_hits(text, reqs)
    sections, contact = _sections(tree), _contact(tree)
    checks = [*sections.values(), contact["email"], contact["phone"]]
    parse = round(100 * sum(checks) / len(checks))
    title_found = in_text(title, text) if title else None
    total = combine(keyword, parse, title_found)
    must = [h for h in hits if h.priority == "must"]
    nice = [h for h in hits if h.priority == "nice"]
    return AtsScore(
        score=round(total), keyword_score=keyword, parse_score=parse,
        must_found=sum(h.found == "exact" for h in must), must_total=len(must),
        nice_found=sum(h.found == "exact" for h in nice), nice_total=len(nice),
        unscored=sum(not r.terms for r in reqs), keywords=hits, sections=sections,
        contact=contact, title=title, title_found=title_found,
    )  # fmt: skip


def combine(keyword: int | None, parse: int, title_found: bool | None) -> float:
    """The total: keywords 80% (70% + title 10% when the title is known), parse 20%."""
    if keyword is None:
        return float(parse) if title_found is None else 0.8 * parse + 20 * title_found
    if title_found is None:
        return KEYWORD_SHARE * keyword + (1 - KEYWORD_SHARE) * parse
    return (
        (KEYWORD_SHARE - TITLE_SHARE) * keyword + 100 * TITLE_SHARE * title_found
        + (1 - KEYWORD_SHARE) * parse
    )  # fmt: skip

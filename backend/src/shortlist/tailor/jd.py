"""JD analysis (M3-T3; docs/TAILORING_PIPELINE.md → analyze_jd).

A model reads the posting into requirements; code keeps only what the posting says: every `term`
must occur in the JD text (symbol-aware, case-insensitive), and the requirement count is capped.
A requirement whose terms were all invented keeps its text but loses them, so it can never be
matched by a term the JD doesn't contain.
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shortlist.llm.port import ModelPort, PromptRef, RunCtx
from shortlist.rules import canon
from shortlist.tailor.types import Priority, Requirement, RequirementKind

PROMPT = PromptRef(name="analyze_jd")
MAX_REQUIREMENTS = 25
MAX_JD_CHARS = 20_000  # a posting is a few pages; more is not one
MAX_YEARS = 40


class RawRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=300)
    priority: Priority
    kind: RequirementKind = "other"
    terms: list[str] = Field(default_factory=list, max_length=12)
    years: int | None = Field(default=None, ge=0, le=MAX_YEARS)
    knockout: bool = False


class RequirementsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requirements: list[RawRequirement] = Field(max_length=60)


class JdTooLong(ValueError):
    code: Literal["text_too_long"] = "text_too_long"


def in_text(term: str, text: str) -> bool:
    """Whether `term` occurs in `text`, ignoring case, with symbol-aware word boundaries
    ("C++" is found in "C++ and Go"; "Go" is not found in "Google")."""
    cleaned = " ".join(term.split())
    if not cleaned:
        return False
    pattern = r"(?<![\w+#])" + re.escape(cleaned) + r"(?![\w+#])"
    return re.search(pattern, text, re.IGNORECASE) is not None


def guard_requirements(raw: list[RawRequirement], jd: str) -> list[Requirement]:
    out: list[Requirement] = []
    for item in raw[:MAX_REQUIREMENTS]:
        terms = [
            t for t in dict.fromkeys(" ".join(t.split()) for t in item.terms) if in_text(t, jd)
        ]
        skills: list[str] = []
        for term in terms:
            for name in canon.canonical_skills(term):
                if name not in skills:
                    skills.append(name)
        out.append(
            Requirement(
                id=f"q_{len(out) + 1}", text=" ".join(item.text.split()), priority=item.priority,
                kind=item.kind, terms=terms, skills=skills, years=item.years,
                knockout=item.knockout,
            )
        )  # fmt: skip
    return out


async def analyze_jd(port: ModelPort, jd_text: str, *, run: RunCtx) -> list[Requirement]:
    jd = " ".join(jd_text.split())
    if len(jd) > MAX_JD_CHARS:
        raise JdTooLong(f"the job description is longer than {MAX_JD_CHARS} characters")
    out = await port.structured("extract", PROMPT, {"jd": jd}, RequirementsOutput, run=run)
    return guard_requirements(out.requirements, jd)

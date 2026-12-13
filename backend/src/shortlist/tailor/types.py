"""Core tailoring types (docs/TAILORING_PIPELINE.md → Core types). Pydantic everywhere a value
crosses a boundary: the database, a model's output, the API."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

_MODEL = ConfigDict(extra="forbid", frozen=True)

FactKind = Literal[
    "role",
    "achievement",
    "metric",
    "skill_use",
    "credential",
    "education",
    "project",
    "scope",
    "other",
]
FactSource = Literal["resume", "context", "answer"]
Priority = Literal["must", "nice"]
RequirementKind = Literal["skill", "experience", "education", "credential", "domain", "other"]
ClaimState = Literal["met", "confirm", "gap"]
Match = Literal["direct", "equivalent", "adjacent", "none"]
CardType = Literal["yes_no", "number", "short_text", "keywords"]  # keywords: the picker (D-88)
CARD_UNITS = frozenset({"%", "x", "users", "people", "teams", "hours", "days", "$"})

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class Fact(BaseModel):
    """Something the user has shown: a quote from the resume, their context text, or a card answer.
    Every claim the AI writes cites fact ids (REVISED.md §1)."""

    model_config = _MODEL

    id: str  # "f_12"
    kind: FactKind
    text: str  # a verbatim quote (whitespace-normalised) for resume and context facts
    source: FactSource
    node_id: str | None = None  # resume facts: the node quoted
    span: tuple[int, int] | None = None  # offsets into the node's (or context's) plain text
    answer_id: str | None = None  # answer facts
    skills: list[str] = Field(default_factory=list)  # canonical names (rules/canon.py)
    numbers: list[str] = Field(default_factory=list)  # as written: "40%", "2M", "100,000"
    period: str | None = None  # dates of the enclosing entry


class Requirement(BaseModel):
    model_config = _MODEL

    id: str  # "q_3"
    text: str
    priority: Priority
    kind: RequirementKind
    terms: list[str] = Field(default_factory=list)  # exact JD wording a recruiter would search
    skills: list[str] = Field(default_factory=list)  # canonical
    years: int | None = None
    knockout: bool = False  # work authorisation, clearance


class ClaimItem(BaseModel):
    model_config = _MODEL

    requirement_id: str
    state: ClaimState
    match: Match
    fact_ids: list[str] = Field(default_factory=list)
    rationale: str = Field(max_length=160)
    gap_suggestion: str | None = Field(default=None, max_length=120)


class KeywordOption(BaseModel):
    """One term in the keyword picker (D-88): the posting's own word for a requirement the page
    doesn't show, and the ATS match points ticking it alone would add."""

    model_config = _MODEL

    term: str = Field(max_length=60)
    requirement_id: str
    priority: Priority
    gain: int = 0


class Card(BaseModel):
    model_config = _MODEL

    id: str
    type: CardType
    question: str = Field(max_length=120)  # second person, no jargon
    why: str = Field(max_length=100)  # what it unlocks on the page
    unit: str | None = None  # number cards: one of CARD_UNITS
    context: str | None = Field(default=None, max_length=160)  # the bullet asked about
    hint: str | None = Field(default=None, max_length=100)  # a generic example answer
    key: str  # reuse key: skill:<canonical>, metric:<resume>:<node>, own:<resume>:<node>
    requirement_id: str | None = None
    node_id: str | None = None
    value: float = 0.0  # ranking score
    options: list[KeywordOption] = Field(default_factory=list)  # keywords cards only

# Ported from v1 backend/agents/agent1_jd_intelligence.py, backend/agents/agent5_linter.py@v1-final
"""Term matching, canonical skill ids and spellings (docs/WRITING_RULES.md, TAILORING_PIPELINE.md).

Two matching directions with opposite safe defaults (D-44):

- `supports(text, term)` is **strict**. Use it to ask "does this fact show the skill?". A false
  yes becomes an unsupported "met" claim. In prose, single letters (C, R) and ordinary-word
  skills (Go, Rust, Flask, Spring, …) never count, and other short terms need exact case (IT,
  not "it"). In skills rows, short terms match only as whole tokens.
- `mentions(text, term)` is **loose**. Use it to ask "does this new text claim the skill?" (the
  verifier's skills check). A false yes fails an op safely. It ignores case and matches single
  letters everywhere.

Ported from v1 (docs/MIGRATION_FROM_V1.md):

- F17: symbol-aware boundaries. `C++` and `C#` match literally, "intern" doesn't match
  "internal", "Go" doesn't match inside "Google" (F5). Nothing invents a default keyword list.
- F14: GitHub/GitLab → Git is a skills-row display rule (S4) only. It is never part of a skill's
  identity, so GitHub, GitLab and Git stay three different skills (D-10), and "GitHub Actions"
  and URLs are never rewritten.

These functions only find and suggest; the linter decides what to apply (M3-T4). The
skill-equivalence table (`EQUIVALENTS`) arrives in M3-T4.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

Context = Literal["prose", "skills"]

# WRITING_RULES.md seed list, in canonical form.
CANONICAL_TERMS: tuple[str, ...] = (
    "C", "C++", "JavaScript", "TypeScript", "HTML", "CSS", "React", "Node.js", "Go", "Python",
    "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Docker", "Kubernetes", "Git", "Linux",
    "Bash", "AWS", "GCP", "Azure", "pandas", "NumPy", "scikit-learn", "PyTorch", "TensorFlow",
    "FastAPI", "Django", "Flask", "LangChain", "LangGraph", "SolidWorks", "AutoCAD", "MATLAB",
    "CATIA V5",
)  # fmt: skip

# Spellings that are wrong in any context (beyond letter case), mapped to the canonical form.
# Pure spelling fixes for the same skill, never equivalences between different skills.
VARIANTS: dict[str, str] = {
    "react.js": "React",
    "reactjs": "React",
    "golang": "Go",
    "nodejs": "Node.js",
    "node js": "Node.js",
    "powerbi": "Power BI",
    "sklearn": "scikit-learn",
    "3-d printing": "3D Printing",
    "3d-printing": "3D Printing",
}

# Slash pairs that must be written as separate items: "C/C++" → "C", "C++".
SPLITS: dict[str, tuple[str, ...]] = {
    "c/c++": ("C", "C++"),
    "javascript/typescript": ("JavaScript", "TypeScript"),
    "html/css": ("HTML", "CSS"),
}

# Skill names that are also ordinary English words or names. In prose, `supports` never counts
# them ("Spring 2022", "Julia's team"), and spelling checks don't flag a lower-case use.
ORDINARY_WORD_SKILLS = frozenset(
    {"go", "rust", "swift", "spark", "excel", "chef", "julia", "flask", "bash", "react",
     "express", "spring", "ruby", "dart", "pandas", "puppet", "salt", "elm"}
)  # fmt: skip

# Terms this short (ignoring spaces) are easy to hit by accident: "Go-to-market", "R&D",
# "Objective-C". A hyphen, `&` or `.` next to them blocks a match.
SHORT_TERM_MAX = 2
# Separators between items in a skills row or tech list.
_ROW_SPLIT = re.compile(r"\s*[,;|/:]\s*")
_SKILLS_ONLY_GIT = re.compile(r"^git(?:hub|lab)$", re.IGNORECASE)


def _validated(term: str) -> str:
    cleaned = " ".join(term.split())
    if not cleaned:
        raise ValueError("empty term")  # an empty term would match everywhere
    return cleaned


def _is_short(term: str) -> bool:
    return len(term.replace(" ", "")) <= SHORT_TERM_MAX


def _is_single_letter(term: str) -> bool:
    return len(term) == 1 and term.isalpha()


def _spellings(term: str) -> tuple[str, ...]:
    """The term plus every VARIANTS spelling of it ("Go" → "Go", "golang")."""
    lower = term.lower()
    return (term, *sorted(k for k, v in VARIANTS.items() if v.lower() == lower))


@lru_cache(maxsize=1024)
def term_pattern(
    term: str, *, case_sensitive: bool = False, guard_short: bool = True
) -> re.Pattern[str]:
    """A pattern matching `term` as a whole term, symbols included.

    With `guard_short`, a term of at most `SHORT_TERM_MAX` characters is also blocked by a
    neighbouring `-`, `&` or `.` ("Go-to-market", "R&D"). `mentions` turns that off, so
    "Go-based" still counts as mentioning Go.
    """
    term = _validated(term)
    body = r"\s+".join(re.escape(part) for part in term.split())
    if guard_short and _is_short(term):
        before, after = r"(?<![\w+#&.\-])", r"(?![\w+#&\-])"
    else:
        before, after = r"(?<![\w+#])", r"(?![\w+#])"
    return re.compile(before + body + after, 0 if case_sensitive else re.IGNORECASE)


def _row_tokens(text: str) -> list[str]:
    return [t for t in _ROW_SPLIT.split(text.strip()) if t]


def _is_ordinary_word(term: str) -> bool:
    return term.lower() in ORDINARY_WORD_SKILLS


def _prose_case_form(term: str) -> str:
    """The exact case a short term must have in prose: "ML" and "IT", never "ml" or "It".

    Canonical terms keep their canonical case; any other short id is upper-cased, which fails
    closed for mixed-case ids such as "Qt" (they then need a skills row or a card).
    """
    canonical = _CANONICAL_BY_LOWER.get(term.lower())
    return canonical if canonical is not None else term.upper()


def supports(text: str, term: str, *, context: Context) -> bool:
    """Strict: whether `text` shows `term` (for fact support; a false yes is a false claim).

    Known gap (O-12): in prose, a term longer than 2 characters that isn't in
    `ORDINARY_WORD_SKILLS` still matches whatever its case, so "Fluent in Spanish" supports the
    CFD tool Fluent. Settle O-12 before M3-T4 wires this into `guard_claims`.
    """
    term = _validated(term)
    if context == "skills":
        if _is_short(term):
            # Whole row tokens only: "C" is in "C, C++" but not in "Objective-C" or "R&D".
            # Case doesn't matter here: a skills-row item is a skill name, even "go".
            wanted = {s.lower() for s in _spellings(term)}
            return any(tok.lower() in wanted for tok in _row_tokens(text))
        return any(term_pattern(s).search(text) for s in _spellings(term))
    # Prose. Single letters never count. Ordinary-word skills count only through a spelling
    # that isn't an ordinary word ("golang" for Go): "Spring 2022", "Julia's team" and "rust
    # from castings" don't. Facts for those come from skills rows, tech lists or cards.
    if _is_single_letter(term):
        return False
    if _is_ordinary_word(term):
        unambiguous = [s for s in _spellings(term) if s.lower() not in ORDINARY_WORD_SKILLS]
        return any(term_pattern(s).search(text) for s in unambiguous)
    if _is_short(term):  # "on time" is not IT, "50 ml" is not ML
        return term_pattern(_prose_case_form(term), case_sensitive=True).search(text) is not None
    return any(term_pattern(s).search(text) for s in _spellings(term))


def mentions(text: str, term: str) -> bool:
    """Loose: whether `text` might claim `term` (for checking new text; a false yes fails safe)."""
    return any(
        term_pattern(s, guard_short=False).search(text) for s in _spellings(_validated(term))
    )


def find_terms(text: str, vocabulary: Iterable[str], *, context: Context) -> list[str]:
    """Vocabulary terms that `text` supports, in vocabulary order. Empty when none are."""
    return [term for term in vocabulary if supports(text, term, context=context)]


def find_mentions(text: str, vocabulary: Iterable[str]) -> list[str]:
    """Vocabulary terms that `text` may mention, in vocabulary order."""
    return [term for term in vocabulary if mentions(text, term)]


@dataclass(frozen=True)
class SpellingIssue:
    start: int
    end: int
    found: str
    suggestion: str


_CANONICAL_BY_LOWER = {term.lower(): term for term in CANONICAL_TERMS}


@lru_cache(maxsize=1)
def _issue_pattern() -> re.Pattern[str]:
    keys = sorted({*VARIANTS, *SPLITS, *_CANONICAL_BY_LOWER}, key=len, reverse=True)
    alternatives = "|".join(r"\s+".join(re.escape(p) for p in k.split()) for k in keys)
    return re.compile(r"(?<![\w+#])(?:" + alternatives + r")(?![\w+#])", re.IGNORECASE)


def _suggest(found: str, *, context: Context) -> str | None:
    key = " ".join(found.lower().split())
    if key in SPLITS:
        return ", ".join(SPLITS[key])
    if key in VARIANTS:
        return VARIANTS[key]
    canonical = _CANONICAL_BY_LOWER.get(key)
    if canonical is None or found == canonical:
        return None
    if context == "prose" and (key in ORDINARY_WORD_SKILLS or _is_single_letter(canonical)):
        return None
    return canonical


def spelling_issues(text: str, *, context: Context) -> list[SpellingIssue]:
    """Non-canonical spellings in `text` (rule B8), left to right."""
    issues = []
    for m in _issue_pattern().finditer(text):
        suggestion = _suggest(m.group(), context=context)
        if suggestion is not None:
            issues.append(SpellingIssue(m.start(), m.end(), m.group(), suggestion))
    return issues


def canonical_skills(token: str) -> tuple[str, ...]:
    """Canonical skill ids for one skills-row token. Spelling and case only, never S4.

    "react.js" → ("React",), "C/C++" → ("C", "C++"). Unknown tokens are kept as written.
    """
    stripped = " ".join(token.split())
    if not stripped:
        return ()
    key = stripped.lower()
    if key in SPLITS:
        return SPLITS[key]
    if key in VARIANTS:
        return (VARIANTS[key],)
    return (_CANONICAL_BY_LOWER.get(key, stripped),)


def skills_row_display(token: str) -> tuple[str, ...]:
    """How a skills-row token should be written (rules B8 and S4): GitHub/GitLab → Git."""
    if _SKILLS_ONLY_GIT.match(token.strip()):
        return ("Git",)
    return canonical_skills(token)

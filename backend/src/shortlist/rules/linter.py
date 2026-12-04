# Ported from v1 backend/agents/agent5_linter.py@v1-final
"""Writing-rules patterns (docs/WRITING_RULES.md). The full linter arrives in M3-T4.

These are the raw detectors ported from v1 `agents/agent5_linter.py`. They only detect.
v2 never auto-fixes the user's text (rules are suggestions on user text, errors on AI text), and
dates belong to the user, so nothing here rewrites a date. Ported fixes
(docs/MIGRATION_FROM_V1.md):

- F15: "I/O" (and "I-beam", "MySQL", "US") isn't a pronoun.
- F16: `MM-YYYY` and `YYYY-MM` are single dates, not ranges. Month names include May, Jun and Jul,
  with an optional period.
- F14 lives in `canon.py` (GitHub → Git in skills rows only).
"""

import re
from dataclasses import dataclass

# B2: personal pronouns, with contractions and reflexives. Case-sensitive on purpose: "US" and
# "ME" are abbreviations. A neighbouring `/`, `-`, apostrophe or `.letter` means part of a token
# ("I/O", "I-beam").
# Known limit: a roman numeral "I" ("Phase I") is reported; M3-T4 decides whether that matters.
_APOS = "'" + chr(0x2019)  # straight and curly apostrophes
_DASHES = chr(0x2013) + chr(0x2014)  # en dash, em dash
PRONOUN = re.compile(
    rf"(?<![\w/.\-{_APOS}])"
    rf"(?:I(?:[{_APOS}](?:m|ve|d|ll))?|[Ww]e(?:[{_APOS}](?:ve|re|d|ll))?"
    r"|[Mm]e|[Mm]y(?:self)?|[Mm]ine|[Oo]ur(?:s|selves)?|[Uu]s)"
    rf"(?![\w/{_APOS}\-]|\.\w)"
)

# B3: weak openers at the start of a bullet, in any tense ("Helped", "Helps", "Helping"),
# since current roles are written in the present tense.
WEAK_OPENERS: tuple[str, ...] = (
    "Assisted", "Aided", "Helped", "Worked on", "Participated in", "Collaborated with",
    "Responsible for", "Tasked with", "Coded", "Ran", "Learned",
)  # fmt: skip
_WEAK_OPENER_FORMS = (
    r"assist(?:s|ed|ing)?", r"aid(?:s|ed|ing)?", r"help(?:s|ed|ing)?",
    r"work(?:s|ed|ing)?\s+on", r"participat(?:es?|ed|ing)\s+in",
    r"collaborat(?:es?|ed|ing)\s+with", r"responsible\s+for", r"task(?:ed)?\s+with",
    r"cod(?:es?|ed|ing)", r"r[au]ns?|running", r"learn(?:s|ed|t|ing)?",
)  # fmt: skip
WEAK_OPENER = re.compile(r"^\s*(?:" + "|".join(_WEAK_OPENER_FORMS) + r")\b", re.IGNORECASE)

# B4: buzzword verbs, in any inflection ("utilize", "utilised", "leveraging").
BUZZWORD_VERB = re.compile(
    r"\b(?:utili[sz]|leverag|spearhead|revolutioni[sz]|orchestrat|synergi[sz]|pioneer)"
    r"(?:e|es|ed|ing|s)?\b",
    re.IGNORECASE,
)

# B5: filler adverbs and self-praise.
FILLER_WORDS: tuple[str, ...] = (
    "Successfully", "Diligently", "Innovatively", "Expertly", "Passionate", "Disruptive",
    "Seamlessly", "Cutting-edge",
)  # fmt: skip
_FILLER_FORMS = (
    r"successfully", r"diligently", r"innovatively", r"expertly", r"passionate(?:ly)?",
    r"disruptive(?:ly)?", r"seamless(?:ly)?", r"cutting[\s\-]+edge",
)  # fmt: skip
FILLER = re.compile(r"(?<![\w\-])(?:" + "|".join(_FILLER_FORMS) + r")(?![\w\-])", re.IGNORECASE)

# Dates (F16). Used to read the document's conventions, e.g. "dates end in Present".
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
_YEAR = r"(?:19|20)\d\d"
_NUMERIC_MONTH = r"(?:0?[1-9]|1[0-2])"
_SINGLE_DATE = (
    rf"(?:{MONTH}\s*(?:\d{{1,2}},?\s*)?{_YEAR}"  # May 2021, Sept. 3, 2019
    rf"|{_NUMERIC_MONTH}\s*[/.\-]\s*{_YEAR}"  # 06-2022, 6/2022
    rf"|{_YEAR}\s*[/.\-]\s*{_NUMERIC_MONTH}(?!\d)"  # 2022-06
    rf"|{_YEAR}|{MONTH})"  # 2021, Present-less "May"
)
CURRENT_WORDS = r"(?:Present|Current|Currently|Now|Ongoing|Till Date|To Date)"
DATE_RANGE = re.compile(
    rf"^\s*(?P<start>{_SINGLE_DATE})"
    rf"\s*(?:[\-{_DASHES}]+|to|until)\s*"
    rf"(?P<end>{CURRENT_WORDS}|{_SINGLE_DATE})\s*$",
    re.IGNORECASE,
)
_CURRENT_END = re.compile(rf"(?:^|[\s\-{_DASHES}]){CURRENT_WORDS}\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class DateRange:
    start: str
    end: str


def split_date_range(text: str) -> DateRange | None:
    """Split "May 2021 - Jul. 2022" into its two ends. A single date ("06-2022") gives None."""
    m = DATE_RANGE.match(text)
    if m is None:
        return None
    return DateRange(m.group("start").strip(), m.group("end").strip())


def is_current(dates: str) -> bool:
    """Whether an entry's dates end in Present, Current, Now, … (WRITING_RULES.md → tense)."""
    return _CURRENT_END.search(dates) is not None


# ---------------------------------------------------------------------------- the small linter
# REVISED.md §6: only the error-level rules that catch real problems. Warnings (line count,
# orphans, metric placement) and the document-convention detection are not in v1.

PLACEHOLDER = re.compile(
    r"\[[^\]]{0,40}\]|\{[^}]{0,40}\}|\bTBD\b|\bTODO\b|\bXX+%?|\bX%|\bN/A\b|lorem ipsum|\?\?+",
    re.IGNORECASE,
)
BROKEN_NUMBER = re.compile(
    r"(?<![\d)\w])%|\bNaN\b|\bnull\b|\bundefined\b|\b\d+\s*%{2,}|\b\d+\.\.\d+\b|\bInfinity\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LintIssue:
    rule: str  # B1 (empty) B2 B3 B4 B5 B8, P1 (placeholder), N1 (broken number)
    message: str


def lint_bullet(text: str) -> list[LintIssue]:
    """Error-level problems in text the AI wrote for a bullet. An empty list means it may stand."""
    from shortlist.rules.canon import spelling_issues  # local: canon imports nothing from here

    issues: list[LintIssue] = []
    if not text.strip():
        return [LintIssue("B1", "the bullet is empty")]
    if PLACEHOLDER.search(text):
        issues.append(LintIssue("P1", "contains a placeholder"))
    if BROKEN_NUMBER.search(text):
        issues.append(LintIssue("N1", "contains a broken number"))
    if PRONOUN.search(text):
        issues.append(LintIssue("B2", "uses a personal pronoun"))
    if WEAK_OPENER.search(text):
        issues.append(LintIssue("B3", "opens with a weak verb"))
    if BUZZWORD_VERB.search(text):
        issues.append(LintIssue("B4", "uses a buzzword verb"))
    if FILLER.search(text):
        issues.append(LintIssue("B5", "uses filler or self-praise"))
    if spelling_issues(text, context="prose"):
        issues.append(LintIssue("B8", "uses a non-canonical spelling"))
    return issues

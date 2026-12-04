"""Deterministic checks on text the AI wrote (M3-T8; docs/TAILORING_PIPELINE.md → Verification).

Each check returns a short reason when the text breaks it, or None. They never rewrite; a failing
op is dropped and the user's original text stays (REVISED.md §6: no fix loop). Order: numbers,
skills, identity drift, writing rules. The model-based support check runs after these (`verify.py`).
"""

import re
from collections.abc import Iterable, Mapping, Sequence

from shortlist.docmodel.models import ContentTree, Node
from shortlist.docmodel.tree import walk
from shortlist.rules import canon
from shortlist.rules.linter import lint_bullet
from shortlist.tailor.claim_map import skill_shown
from shortlist.tailor.facts import numbers_in
from shortlist.tailor.types import Fact

ROUND_DOWN = 0.9  # "~40%" may stand for 42%: a number may be rounded down to this share, never up
SUFFIX = {"k": 1e3, "m": 1e6, "b": 1e9}
YEAR = re.compile(r"\b(?:19|20)\d\d\b")
MONTH_YEAR = re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(?:19|20)\d\d\b",
    re.IGNORECASE,
)


def _value(token: str) -> tuple[float, str] | None:
    """(value, unit class) of a number token: "40%" -> (40, "%"), "2M" -> (2e6, "")."""
    m = re.match(r"^(\$?)(\d[\d,]*(?:\.\d+)?)\s?(%|[KkMmBb]|x|\+)?$", token.strip())
    if not m:
        return None
    number = float(m.group(2).replace(",", ""))
    suffix = (m.group(3) or "").lower()
    if suffix in SUFFIX:
        return number * SUFFIX[suffix], m.group(1)
    return number, m.group(1) + suffix


def number_problem(text: str, cited: Sequence[Fact], origin: str = "") -> str | None:
    """Every number in `text` must come from a cited fact (or already be in the text being
    rewritten): the same figure, or the fact's figure rounded down. Inflating fails."""
    sources = [t for f in cited for t in [*f.numbers, *numbers_in(f.text)]] + numbers_in(origin)
    known = {s.strip() for s in sources}
    values = [v for s in sources if (v := _value(s)) is not None]
    for token in numbers_in(text):
        if token.strip() in known:
            continue
        mine = _value(token)
        if mine is None:
            return f"the number {token} is not in the cited facts"
        ok = any(
            unit == mine[1] and ROUND_DOWN * val <= mine[0] <= val for val, unit in values
        )  # fmt: skip
        if not ok:
            return f"the number {token} is not in the cited facts"
    return None


def skill_problem(
    text: str, cited: Sequence[Fact], vocabulary: Iterable[str], origin: str = ""
) -> str | None:
    """Every technology the text mentions (loosely, so a false yes fails safe) must be shown by a
    cited fact, or already be in the text being rewritten."""
    for term in canon.find_mentions(text, dict.fromkeys(vocabulary)):
        if origin and canon.mentions(origin, term):
            continue
        if not any(skill_shown(term, f) for f in cited):
            return f"{term} is not shown by the cited facts"
    return None


def drift_problem(
    text: str, cited: Sequence[Fact], tree: ContentTree, entry_id: str | None, origin: str = ""
) -> str | None:
    """No identity drift: the text names no employer, title, school or date that the cited facts
    and its own entry don't. Dates (years, month years) and the other entries' orgs and titles."""
    allowed = " ".join([f.text for f in cited] + [origin])
    entry = next((n for n in walk(tree.root) if n.id == entry_id), None) if entry_id else None
    if entry is not None:
        allowed += " " + " ".join(entry.fields.get(k, "") for k in ("title", "org", "dates"))
    for found in [*MONTH_YEAR.findall(text), *YEAR.findall(text)]:
        if found.lower() not in allowed.lower():
            return f"the date {found} is not in the cited facts"
    for node in walk(tree.root):
        if node.kind != "entry" or node.id == entry_id:
            continue
        for key in ("org", "title"):
            name = node.fields.get(key, "").strip()
            if len(name) > 3 and re.search(re.escape(name), text, re.IGNORECASE) and (
                name.lower() not in allowed.lower()
            ):  # fmt: skip
                return f"names {name}, which the cited facts don't"
    return None


def writing_problem(text: str) -> str | None:
    issues = lint_bullet(text)
    return "; ".join(f"{i.rule} {i.message}" for i in issues) if issues else None


def vocabulary(facts: Mapping[str, Fact], requirement_skills: Iterable[str]) -> list[str]:
    """What counts as a technology term: the canonical list, every fact's skills and the JD's."""
    out = [*canon.CANONICAL_TERMS, *requirement_skills]
    for f in facts.values():
        out.extend(f.skills)
    return list(dict.fromkeys(out))


def entry_of(tree: ContentTree, node_id: str | None) -> Node | None:
    """The entry that contains a node (or the node itself if it is one)."""
    if node_id is None:
        return None

    def search(node: Node, entry: Node | None) -> Node | None:
        here = node if node.kind == "entry" else entry
        if node.id == node_id:
            return here
        for child in node.children:
            found = search(child, here)
            if found is not None:
                return found
        return None

    return search(tree.root, None)

"""Coverage and the gap note (M3-T10; docs/TAILORING_PIPELINE.md → Gap note and coverage).

Both are counted from the settled claim items in code. Nothing here ever reaches the page."""

from collections.abc import Mapping, Sequence
from typing import Any

from shortlist.tailor.fit import Fitted
from shortlist.tailor.types import Card, ClaimItem, Requirement


def coverage(
    reqs: Sequence[Requirement], items: Sequence[ClaimItem], fitted: Fitted | None = None
) -> dict[str, int]:
    met = {i.requirement_id for i in items if i.state == "met"}
    must = [r for r in reqs if r.priority == "must"]
    nice = [r for r in reqs if r.priority != "must"]
    out = {
        "must_met": sum(r.id in met for r in must), "must_total": len(must),
        "nice_met": sum(r.id in met for r in nice), "nice_total": len(nice),
    }  # fmt: skip
    if fitted is not None and fitted.pages is not None:
        # how the page limit went: over_pages > 0 means "still over", shown to the user
        out |= {"pages": fitted.pages, "target_pages": fitted.target, "over_pages": fitted.over,
                "hidden": fitted.hidden, "tightened": fitted.tightened}  # fmt: skip
    return out


def gap_note(
    reqs: Sequence[Requirement],
    items: Sequence[ClaimItem],
    cards: Sequence[Card],
    values: Mapping[str, Any],
) -> dict[str, list[dict[str, str]]]:
    """What the resume doesn't show, with a suggestion; plus the cards the user skipped or said no
    to ("do not claim"). A `confirm` nobody answered counts as a gap."""
    state = {i.requirement_id: i for i in items}
    out: dict[str, list[dict[str, str]]] = {"must": [], "nice": [], "skipped": []}
    for req in reqs:
        item = state.get(req.id)
        if item is not None and item.state == "met":
            continue
        line = {"requirement": req.text}
        if item is not None and item.gap_suggestion:
            line["suggestion"] = item.gap_suggestion
        out["must" if req.priority == "must" else "nice"].append(line)
    for card in cards:
        value = values.get(card.id)
        if value is None or value is False:
            out["skipped"].append({"requirement": card.question})
    return out

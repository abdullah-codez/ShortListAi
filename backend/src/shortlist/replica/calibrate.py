"""Calibration (M2-T7; docs/REPLICA_ENGINE.md §7): tuning spacing, margins and size so the replica's
lines land where the original's do. It never touches the content tree.

The caller supplies `build(style) -> PageModel`: compile the replica for a style and read its PDF
(compiling is the compile worker's business; `replica` can't import it). Each call is one compile,
and `calibrate` makes at most `MAX_COMPILES` (8, REPLICA_ENGINE.md §7).

**Method** (a refinement of the spec's coordinate descent, D-68). Spacing parameters act on baselines
almost linearly: every heading moves all the lines below it by the section gap, every entry by the
entry gap, every bullet after the first by the item separator, and the line spread scales the
leading. So one compiled replica already says how to change them all: with `dy` the replica's
baseline minus the original's for each matched line, a least-squares fit of `dy` on counts (headings
above, entries above, bullets above, lines above) gives a step for every parameter at once. A step
is kept only if the objective (mean |dy| plus a page-count penalty) falls; otherwise it is halved
(step halving) and tried again from the best style so far. It stops early when a kept step gains
less than `MIN_GAIN_PT`. A first step settles text size from the lines' widths, and the left margin
from the lines' left edges. If the replica has the wrong page count, gaps are scaled instead.

Only parameters the adapter really renders are tuned (`PARAMETERS`); Jake's has no spacing knobs
beyond the line spread (D-53), and its text size moves between article class sizes.
"""

import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.models import StyleSpec
from shortlist.docmodel.pagemodel import PageModel
from shortlist.replica.content import Role, inspect_lines
from shortlist.replica.score import align_lines, mean_abs_dy

MAX_COMPILES = 8  # REPLICA_ENGINE.md §7
MIN_GAIN_PT = 0.2  # REPLICA_ENGINE.md §7: stop when a kept step gains less than this
GOOD_ENOUGH_PT = 0.35  # mean |dy| this small is measurement noise: no further compile
LEADING = 1.2  # the generic class's baseline distance in sizes (D-63)
SIZE_STEP = 0.5  # the generic class's base size moves in these steps (REPLICA_ENGINE.md §7)
WIDTH_TOLERANCE = 0.02  # lines this much wider or narrower than the original's change the size
DAMPING = 0.5  # a rejected step is retried at this fraction (step halving)
MIN_DAMPING = 0.2  # below this a rejected step is not worth another compile
PAGE_SCALE_DOWN = 0.8  # gaps shrink to this when the replica has too many pages
PAGE_SCALE_UP = 1.2  # and grow to this when it has too few
MIN_SAMPLES = 4  # matched lines needed to fit a step
ROUND_PT = 2  # parameters are rounded to hundredths of a point
JAKES_CLASS_SIZES_BP = (9.963, 10.909, 11.955)  # the article class sizes (D-53)


@dataclass(frozen=True)
class Parameter:
    path: str  # dotted StyleSpec path
    low: float
    high: float


# What each adapter's template honours (each has a test in its adapter's SUPPORTED_FIELDS).
GENERIC_PARAMETERS = (
    Parameter("page.margins_pt.top", 18.0, 72.0),
    Parameter("page.margins_pt.left", 18.0, 72.0),
    Parameter("spacing.section_gap_pt", 0.0, 24.0),
    Parameter("heading.space_after_pt", 0.0, 24.0),
    Parameter("spacing.entry_gap_pt", 0.0, 18.0),
    Parameter("bullets.item_sep_pt", 0.0, 12.0),
    Parameter("spacing.line_spread", 0.8, 1.5),
)
JAKES_PARAMETERS = (
    Parameter("page.margins_pt.top", 18.0, 72.0),
    Parameter("page.margins_pt.left", 18.0, 72.0),
    Parameter("spacing.line_spread", 0.8, 1.5),
)
PARAMETERS = {"generic": GENERIC_PARAMETERS, "jakes": JAKES_PARAMETERS}
GAP_PATHS = frozenset({
    "spacing.section_gap_pt", "heading.space_after_pt", "spacing.entry_gap_pt",
    "bullets.item_sep_pt",
})  # fmt: skip


class CalibrationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    style: StyleSpec
    compiles: int
    objective_before: float  # mean |dy| in pt (plus the page penalty)
    objective_after: float
    history: list[float]  # the objective after each compile
    stopped: str  # why it stopped


def _get(data: dict[str, Any], path: str) -> float:
    node: Any = data
    for key in path.split("."):
        node = node[key]
    return float(node)


def _set(data: dict[str, Any], path: str, value: float) -> None:
    *head, last = path.split(".")
    node = data
    for key in head:
        node = node[key]
    node[last] = value


def _with(style: StyleSpec, changes: dict[str, float]) -> StyleSpec:
    data = style.model_dump(mode="json")
    for path, value in changes.items():
        _set(data, path, value)
    return StyleSpec.model_validate(data)


def _clamped(style: StyleSpec, params: Sequence[Parameter], raw: dict[str, float]) -> StyleSpec:
    by_path = {p.path: p for p in params}
    fixed = {
        path: round(max(by_path[path].low, min(by_path[path].high, value)), ROUND_PT)
        for path, value in raw.items()
    }
    return _with(style, fixed)


# ---------------------------------------------------------------------------- the fit


def _features(roles: Sequence[Role], j: int, base: float) -> dict[str, float]:
    """The counts above replica line `j` that each parameter's step multiplies."""
    headings_through = headings_before = entries = items = 0
    for k in range(j + 1):
        role = roles[k]
        prev = roles[k - 1] if k else None
        if role is Role.SECTION_HEADING:
            headings_through += 1
            if k < j:
                headings_before += 1
        elif role is Role.ENTRY_ROW and prev is not Role.ENTRY_ROW:
            entries += 1
        elif role is Role.BULLET and prev in (Role.BULLET, Role.BULLET_CONT):
            items += 1
    return {
        "page.margins_pt.top": 1.0,
        "spacing.section_gap_pt": float(headings_through),
        "heading.space_after_pt": float(headings_before),
        "spacing.entry_gap_pt": float(entries),
        "bullets.item_sep_pt": float(items),
        "spacing.line_spread": j * LEADING * base,
    }


def _fit(
    original: PageModel, replica: PageModel, style: StyleSpec, params: Sequence[Parameter]
) -> dict[str, float] | None:
    """The change to each baseline-acting parameter that would cancel the measured `dy`, or None
    when there are too few matched lines on the same page to fit one."""
    pairs, _ = align_lines(original, replica)
    info = inspect_lines(replica)
    if len(info) < 1:
        return None
    roles = [i.role for i in info]
    paths = [p.path for p in params if p.path != "page.margins_pt.left"]
    rows: list[list[float]] = []
    target: list[float] = []
    height = original.pages[0].height
    for p in pairs:
        if abs(p.dy) >= 0.5 * height or p.replica >= len(roles):  # across a page break: no signal
            continue
        feats = _features(roles, p.replica, style.fonts.base_size_pt)
        rows.append([feats[path] for path in paths])
        target.append(p.dy)
    if len(rows) < MIN_SAMPLES:
        return None
    matrix = np.array(rows)
    used = [k for k in range(len(paths)) if np.any(matrix[:, k] != 0)]
    if not used:
        return None
    solution, *_ = np.linalg.lstsq(matrix[:, used], np.array(target), rcond=None)
    out = {paths[k]: float(solution[n]) for n, k in enumerate(used)}
    # line_spread's column multiplies natural leading: its coefficient is already in spreads
    return out


def _left_shift(original: PageModel, replica: PageModel) -> float:
    pairs, _ = align_lines(original, replica)
    dx = [p.dx for p in pairs]
    return float(statistics.median(dx)) if dx else 0.0


def _width_ratio(original: PageModel, replica: PageModel) -> float:
    pairs, _ = align_lines(original, replica)
    o = [ln for p in original.pages for ln in p.lines if ln.text.strip()]
    r = [ln for p in replica.pages for ln in p.lines if ln.text.strip()]
    ratios = [
        (r[p.replica].x1 - r[p.replica].x0) / (o[p.original].x1 - o[p.original].x0)
        for p in pairs
        if o[p.original].x1 - o[p.original].x0 > 0
    ]
    return float(statistics.median(ratios)) if ratios else 1.0


def _resized(style: StyleSpec, ratio: float) -> StyleSpec | None:
    """The style with the base size moved one step toward the original's text width, if the
    lines' widths say it is off."""
    if abs(ratio - 1.0) <= WIDTH_TOLERANCE:
        return None
    size = style.fonts.base_size_pt
    if style.adapter == "jakes":
        choices = JAKES_CLASS_SIZES_BP
        want = size / ratio
        nearest = min(choices, key=lambda c: abs(c - want))
        new = nearest if abs(nearest - size) > SIZE_STEP / 2 else size
    else:
        new = round(size / ratio / SIZE_STEP) * SIZE_STEP
        new = max(8.0, min(13.0, new))
    if abs(new - size) < SIZE_STEP / 2:
        return None
    return _with(style, {"fonts.base_size_pt": new})


# ---------------------------------------------------------------------------- the loop


def _propose(
    style: StyleSpec,
    original: PageModel,
    replica: PageModel,
    params: Sequence[Parameter],
    damp: float,
    *,
    first: bool,
) -> StyleSpec | None:
    """The next style to try, or None when nothing is left to change."""
    if first and (resized := _resized(style, _width_ratio(original, replica))) is not None:
        return resized
    data = style.model_dump(mode="json")
    if len(original.pages) != len(replica.pages):  # the page count is wrong: scale the gaps
        factor = PAGE_SCALE_DOWN if len(replica.pages) > len(original.pages) else PAGE_SCALE_UP
        raw = {
            p.path: _get(data, p.path) * (1 + (factor - 1) * damp)
            for p in params
            if p.path in GAP_PATHS
        }
    else:
        step = _fit(original, replica, style, params)
        if step is None:
            return None
        raw = {path: _get(data, path) - damp * delta for path, delta in step.items()}
        if any(p.path == "page.margins_pt.left" for p in params):
            raw["page.margins_pt.left"] = _get(data, "page.margins_pt.left") - damp * _left_shift(
                original, replica
            )
    candidate = _clamped(style, params, raw)
    return None if candidate == style else candidate


def calibrate(
    original: PageModel,
    style: StyleSpec,
    build: Callable[[StyleSpec], PageModel],
    *,
    max_compiles: int = MAX_COMPILES,
) -> CalibrationResult:
    """Tune `style` against `original`; `build` compiles the replica for a style (one compile per
    call). Always returns a style at least as good as the one it was given."""
    params = PARAMETERS.get(style.adapter)
    if params is None:
        raise ValueError(f"no calibration parameters for adapter {style.adapter!r}")
    replica = build(style)
    best_style, best_model = style, replica
    best = before = mean_abs_dy(original, replica)
    history = [best]
    compiles, damp, stopped, first = 1, 1.0, "out of compiles", True
    while compiles < max_compiles:
        if best <= GOOD_ENOUGH_PT:
            stopped = "close enough"
            break
        candidate = _propose(best_style, original, best_model, params, damp, first=first)
        first = False
        if candidate is None:
            stopped = "nothing left to change"
            break
        model = build(candidate)
        compiles += 1
        score = mean_abs_dy(original, model)
        history.append(score)
        if score < best:
            gain = best - score
            best_style, best_model, best = candidate, model, score
            if gain < MIN_GAIN_PT:
                stopped = "gain below the minimum"
                break
        else:
            damp *= DAMPING  # step halving
            if damp < MIN_DAMPING:
                stopped = "no step helps"
                break
    return CalibrationResult(
        style=best_style, compiles=compiles, objective_before=round(before, 3),
        objective_after=round(best, 3), history=[round(h, 3) for h in history], stopped=stopped,
    )  # fmt: skip


__all__ = ["MAX_COMPILES", "CalibrationResult", "calibrate"]

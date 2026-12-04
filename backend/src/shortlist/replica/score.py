"""Scoring a replica against its original (M2-T6; docs/REPLICA_ENGINE.md §6).

Two measures, both deterministic:

- **Line alignment.** The line lists of the original and the replica are matched by normalised text
  (a sequence alignment over the lists), and each matched pair gets `dy` (baseline), `dx` (left
  edge) and a size difference. `lines_within_tol_pct` counts, out of *all the original's lines*, the
  ones matched with `|dy|` inside the tier's tolerance (A: 1 pt, B: 3 pt): a line the replica wraps
  or words differently is a miss, not skipped. `lines_matched_pct` says how many matched at all.
- **SSIM** per page on grayscale images downscaled to 1000 px tall (numpy only: the same measure
  as `skimage.metrics.structural_similarity` with its default uniform 7 x 7 window, without the
  scikit-image dependency; D-67). A page the replica lacks is compared with a blank one.

`passed` is the spec's: `lines_within_tol_pct >= 95`, the same page count, and `ssim_min >= T`.
`T` is set from the corpus in M2-T9 (`SSIM_THRESHOLD` is provisional until then).

Images come from the caller (`replica` can't import `compile`): the scorer takes grayscale arrays.
"""

import difflib
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.pagemodel import Line, PageModel
from shortlist.replica.content import bullet_lead

Image = npt.NDArray[np.uint8]

TOLERANCE_PT = {"A": 1.0, "B": 3.0}  # REPLICA_ENGINE.md §6 (the Gate M2 tolerances)
PASS_LINES_PCT = 95.0  # REPLICA_ENGINE.md §6
SSIM_THRESHOLD = 0.90  # provisional; M2-T9 sets T from the corpus (replica_thresholds.yaml)
SSIM_HEIGHT_PX = 1000  # REPLICA_ENGINE.md §6: images are downscaled to this height
SSIM_WINDOW = 7  # the uniform window of skimage's default
_C1 = (0.01 * 255) ** 2  # Wang et al. 2004 constants, 8-bit range
_C2 = (0.03 * 255) ** 2
P95 = 95  # the percentile `p95_abs_dy_pt` reports
UNMATCHED_DY_PT = 1e9  # a line with no partner never counts as within tolerance


class ReplicaScore(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tier: Literal["A", "B"]
    lines_total: int  # lines in the original
    lines_matched_pct: float
    lines_within_tol_pct: float  # of the original's lines: matched and |dy| <= tol
    p95_abs_dy_pt: float  # over matched pairs
    median_dx_pt: float  # over matched pairs
    page_count_match: bool
    ssim_min: float
    ssim_by_page: list[float]
    passed: bool


@dataclass(frozen=True)
class LinePair:
    original: int  # index in the original's line list
    replica: int
    dy: float
    dx: float


def _norm(line: Line) -> str:
    """The line's text with its bullet glyph, spaces and case removed: what must agree."""
    _, spans = bullet_lead(line)
    text = "".join(s.text for s in (spans or line.spans))
    return "".join(c for c in text.casefold() if not c.isspace())


def _flat(model: PageModel) -> list[tuple[int, float, Line]]:
    return [(p.number, p.height, ln) for p in model.pages for ln in p.lines if ln.text.strip()]


def align_lines(original: PageModel, replica: PageModel) -> tuple[list[LinePair], int]:
    """(matched pairs, the original's line count). A pair on another page has a `dy` of the page
    offset plus the baseline difference."""
    a, b = _flat(original), _flat(replica)
    matcher = difflib.SequenceMatcher(
        None, [_norm(x[2]) for x in a], [_norm(x[2]) for x in b], autojunk=False
    )
    pairs = []
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            i, j = block.a + k, block.b + k
            (pa, height, la), (pb, _, lb) = a[i], b[j]
            dy = (pb - pa) * height + (lb.baseline - la.baseline)
            pairs.append(LinePair(i, j, dy, lb.x0 - la.x0))
    return pairs, len(a)


# ------------------------------------------------------------------------------------ images


def _resample_matrix(source: int, target: int) -> npt.NDArray[np.float64]:
    """Area-averaging weights (target x source): each target pixel is the mean of the source span
    it covers, so a downscale keeps thin strokes instead of dropping them."""
    scale = source / target
    edges = np.arange(target + 1) * scale
    lo = np.arange(source, dtype=np.float64)
    hi = lo + 1.0
    overlap = np.minimum(edges[1:, None], hi[None, :]) - np.maximum(edges[:-1, None], lo[None, :])
    weights = np.clip(overlap, 0.0, None)
    sums = weights.sum(axis=1, keepdims=True)
    return np.asarray(weights / np.where(sums == 0, 1.0, sums), dtype=np.float64)


def resize(image: Image, height: int, width: int) -> npt.NDArray[np.float64]:
    if image.shape == (height, width):
        return image.astype(np.float64)
    wy = _resample_matrix(image.shape[0], height)
    wx = _resample_matrix(image.shape[1], width)
    return np.asarray(wy @ image.astype(np.float64) @ wx.T, dtype=np.float64)


def _box(a: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Mean over every SSIM_WINDOW x SSIM_WINDOW window (valid region), via a summed-area table."""
    s = np.pad(a, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    w = SSIM_WINDOW
    total = s[w:, w:] - s[:-w, w:] - s[w:, :-w] + s[:-w, :-w]
    return np.asarray(total / (w * w), dtype=np.float64)


def ssim(x: npt.NDArray[np.float64], y: npt.NDArray[np.float64]) -> float:
    """Mean structural similarity of two equally sized grayscale arrays (0..255)."""
    if x.shape != y.shape:
        raise ValueError(f"image sizes differ: {x.shape} vs {y.shape}")
    mx, my = _box(x), _box(y)
    vx = _box(x * x) - mx * mx
    vy = _box(y * y) - my * my
    cxy = _box(x * y) - mx * my
    num = (2 * mx * my + _C1) * (2 * cxy + _C2)
    den = (mx * mx + my * my + _C1) * (vx + vy + _C2)
    return float(np.mean(num / den))


def page_ssims(original: Sequence[Image], replica: Sequence[Image]) -> list[float]:
    """SSIM for each page of the longer document, on images 1000 px tall. A page one side lacks
    is scored against a blank page."""
    out = []
    for n in range(max(len(original), len(replica))):
        ref = original[n] if n < len(original) else None
        got = replica[n] if n < len(replica) else None
        shape = (ref if ref is not None else got).shape  # type: ignore[union-attr]
        height = SSIM_HEIGHT_PX
        width = max(SSIM_WINDOW + 1, round(shape[1] * height / shape[0]))
        blank = np.full((height, width), 255.0)
        x = resize(ref, height, width) if ref is not None else blank
        y = resize(got, height, width) if got is not None else blank
        out.append(ssim(x, y))
    return out


# ------------------------------------------------------------------------------------ the score


def score_replica(
    original: PageModel,
    replica: PageModel,
    original_images: Sequence[Image],
    replica_images: Sequence[Image],
    *,
    tier: Literal["A", "B"],
    ssim_threshold: float = SSIM_THRESHOLD,
) -> ReplicaScore:
    pairs, total = align_lines(original, replica)
    tol = TOLERANCE_PT[tier]
    within = sum(abs(p.dy) <= tol for p in pairs)
    dys = sorted(abs(p.dy) for p in pairs)
    p95 = float(np.percentile(dys, P95)) if dys else UNMATCHED_DY_PT
    pages = page_ssims(original_images, replica_images)
    lines_pct = 100.0 * within / total if total else 0.0
    same_pages = len(original.pages) == len(replica.pages)
    ssim_min = min(pages) if pages else 0.0
    return ReplicaScore(
        tier=tier, lines_total=total,
        lines_matched_pct=round(100.0 * len(pairs) / total, 2) if total else 0.0,
        lines_within_tol_pct=round(lines_pct, 2), p95_abs_dy_pt=round(p95, 2),
        median_dx_pt=round(float(statistics.median(p.dx for p in pairs)), 2) if pairs else 0.0,
        page_count_match=same_pages, ssim_min=round(ssim_min, 4),
        ssim_by_page=[round(v, 4) for v in pages],
        passed=lines_pct >= PASS_LINES_PCT and same_pages and ssim_min >= ssim_threshold,
    )  # fmt: skip


def mean_abs_dy(original: PageModel, replica: PageModel, page_penalty_pt: float = 200.0) -> float:
    """The calibration objective (§7): mean |dy| over matched lines, plus a large penalty when
    the page counts differ. No matched line at all scores as badly as a mismatch can."""
    pairs, _ = align_lines(original, replica)
    base = float(np.mean([abs(p.dy) for p in pairs])) if pairs else page_penalty_pt
    return base + (page_penalty_pt if len(original.pages) != len(replica.pages) else 0.0)


__all__ = [
    "SSIM_THRESHOLD",
    "LinePair",
    "ReplicaScore",
    "align_lines",
    "mean_abs_dy",
    "score_replica",
    "ssim",
]  # fmt: skip

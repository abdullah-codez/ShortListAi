"""Tiering (REPLICA_ENGINE.md §2): rules evaluated in order; the first that matches decides.

The thresholds are the spec's starting values; M2-T1 calibrates them on the corpus.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from shortlist.docmodel.pagemodel import Line, Page, PageModel

Tier = Literal["A", "B", "C"]

SCANNED_CHARS = 200  # §2 "C: scanned": fewer text chars on page 1
MAX_PAGES = 2  # §2 "C: too long"
IMAGE_SHARE = 0.05  # §2 "C: designed": images over 5% of the page area
TIER_A_MIN = 0.80  # §2 "A": best Tier A fingerprint
# Not in §2 (D-62): a page whose unmapped icon-font glyphs exceed this share of all its glyphs is
# C, so a text face mislabelled as an icon font can't lose most of the text silently. The real
# resumes have 2-3 icons in ~3000 glyphs (0.1%); a contact line holds about 4 to 6.
ICON_SHARE_MAX = 0.02
COLUMN_LINE_SHARE = 0.20  # §2 multi-column: each cluster holds ≥ 20% of the lines
COLUMN_OVERLAP = 0.30  # §2 multi-column: clusters overlap over ≥ 30% of the page height
# Not in §2 (D-61): left edges closer than CLUSTER_GAP_PT chain into one cluster, and two
# clusters count as columns only when their left edges are at least COLUMN_GAP of the page width
# apart, so indented bullets under a heading are not a second column.
CLUSTER_GAP_PT = 12.0
COLUMN_GAP = 0.25
# A right-aligned date or location (§2 says to exclude them): a line ending at the text's right
# edge that is shorter than this share of the text width.
RIGHT_EDGE_PT = 3.0
RIGHT_SPAN_MAX = 0.30


class Fingerprinter(Protocol):
    def fingerprint(self, model: PageModel) -> float: ...


@dataclass(frozen=True)
class TierResult:
    tier: Tier
    reason: str | None  # why it isn't Tier A, for the user (None for A)
    adapter: int | None = None  # index of the winning Tier A adapter


def _image_share(page: Page) -> float:
    area = 0.0
    for im in page.images:
        w = max(0.0, min(im.x1, page.width) - max(im.x0, 0.0))
        h = max(0.0, min(im.bottom, page.height) - max(im.top, 0.0))
        area += w * h
    return area / (page.width * page.height) if page.width and page.height else 0.0


def _icon_share(page: Page) -> float:
    total = len(page.chars) + page.icon_glyphs
    return page.icon_glyphs / total if total else 0.0


def _column_lines(page: Page) -> list[Line]:
    lines = [ln for ln in page.lines if ln.text.strip()]
    if not lines:
        return []
    left = min(ln.x0 for ln in lines)
    right = max(ln.x1 for ln in lines)
    width = max(right - left, 1.0)
    return [
        ln for ln in lines
        if not (right - ln.x1 <= RIGHT_EDGE_PT and (ln.x1 - ln.x0) < RIGHT_SPAN_MAX * width
                and ln.x0 > left + width / 2)
    ]  # fmt: skip


def is_multi_column(page: Page) -> bool:
    lines = sorted(_column_lines(page), key=lambda ln: ln.x0)
    if len(lines) < 2:
        return False
    clusters: list[list[Line]] = [[lines[0]]]
    for ln in lines[1:]:
        if ln.x0 - clusters[-1][-1].x0 <= CLUSTER_GAP_PT:
            clusters[-1].append(ln)
        else:
            clusters.append([ln])
    big = [c for c in clusters if len(c) >= COLUMN_LINE_SHARE * len(lines)]
    for i, a in enumerate(big):
        for b in big[i + 1 :]:
            if abs(b[0].x0 - a[0].x0) < COLUMN_GAP * page.width:
                continue
            top = max(min(ln.top for ln in a), min(ln.top for ln in b))
            bottom = min(max(ln.bottom for ln in a), max(ln.bottom for ln in b))
            if bottom - top >= COLUMN_OVERLAP * page.height:
                return True
    return False


def tier_of(model: PageModel, adapters: Sequence[Fingerprinter]) -> TierResult:
    first = model.pages[0] if model.pages else None
    if first is None or sum(len(c.text.strip()) for c in first.chars) < SCANNED_CHARS:
        return TierResult("C", "it looks scanned (no text layer to read)")
    if any(p.rotated_glyphs or p.unreadable_glyphs for p in model.pages):
        return TierResult("C", "some text is rotated or can't be read")
    if any(_icon_share(p) > ICON_SHARE_MAX for p in model.pages):
        return TierResult("C", "too much of the text is in an icon font")
    if model.meta.pages > MAX_PAGES:
        return TierResult("C", f"it has {model.meta.pages} pages (at most {MAX_PAGES} for now)")
    if any(_image_share(p) > IMAGE_SHARE for p in model.pages):
        return TierResult("C", "images cover too much of the page")
    if any(is_multi_column(p) for p in model.pages):
        return TierResult("C", "it has more than one column")
    scores = [a.fingerprint(model) for a in adapters]
    if scores and max(scores) >= TIER_A_MIN:
        return TierResult("A", None, scores.index(max(scores)))
    return TierResult("B", "it isn't a supported template yet (more arrive in M2)")

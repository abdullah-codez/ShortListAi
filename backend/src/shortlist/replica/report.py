"""The HTML side-by-side report (M2-T6; docs/REPLICA_ENGINE.md §6): for each item the original,
the replica and their difference next to the score, so a person can see where a replica drifts.

Images arrive as PNG bytes from the caller (`replica` can't import `compile`, which holds the PNG
encoder). Every string is HTML-escaped. A report built from real resumes shows their pages: such
items are passed with `images=None`, which writes the scores only (SECURITY.md: eval output never
carries a real document).
"""

import base64
import html
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from shortlist.replica.score import Image, ReplicaScore, resize

DIFF_GAIN = 3.0  # how strongly a difference shows in the diff image


@dataclass(frozen=True)
class ReportImages:
    original: bytes  # PNG
    replica: bytes
    diff: bytes


@dataclass(frozen=True)
class ReportItem:
    id: str
    score: ReplicaScore
    images: ReportImages | None = None  # None for items that must not show a page
    notes: Sequence[str] = ()


def diff_image(original: Image, replica: Image) -> Image:
    """White where the pages agree, darker where they differ (replica resized to the original)."""
    a = original.astype(np.float64)
    b = resize(replica, original.shape[0], original.shape[1])
    delta = np.clip(np.abs(a - b) * DIFF_GAIN, 0, 255)
    return np.asarray(255 - delta, dtype=np.uint8)


def _img(label: str, png: bytes) -> str:
    data = base64.b64encode(png).decode("ascii")
    return (
        f'<figure><img alt="{html.escape(label)}" src="data:image/png;base64,{data}">'
        f"<figcaption>{html.escape(label)}</figcaption></figure>"
    )


def _row(item: ReportItem) -> str:
    s = item.score
    verdict = "pass" if s.passed else "fail"
    cells = [
        ("tier", s.tier), ("lines", s.lines_total), ("matched %", s.lines_matched_pct),
        ("within tol %", s.lines_within_tol_pct), ("p95 |dy| pt", s.p95_abs_dy_pt),
        ("median dx pt", s.median_dx_pt), ("pages match", s.page_count_match),
        ("ssim min", s.ssim_min),
    ]  # fmt: skip
    table = "".join(
        f"<tr><th>{html.escape(k)}</th><td>{html.escape(str(v))}</td></tr>" for k, v in cells
    )
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in item.notes)
    pictures = ""
    if item.images is not None:
        pictures = (
            '<div class="pics">'
            + _img("original", item.images.original)
            + _img("replica", item.images.replica)
            + _img("difference", item.images.diff)
            + "</div>"
        )
    return (
        f'<section class="{verdict}"><h2>{html.escape(item.id)} <span>{verdict}</span></h2>'
        f"<table>{table}</table>{'<ul>' + notes + '</ul>' if notes else ''}{pictures}</section>"
    )


def render_report(items: Sequence[ReportItem], title: str = "Replica report") -> str:
    passed = sum(i.score.passed for i in items)
    body = "".join(_row(i) for i in items)
    return (
        "<!doctype html><html lang=en><meta charset=utf-8>"
        f"<title>{html.escape(title)}</title>"
        "<style>body{font:14px system-ui;margin:24px}section{border:1px solid #bbb;margin:16px 0;"
        "padding:12px;border-radius:6px}.pass h2 span{color:#0a7d2c}.fail h2 span{color:#b00020}"
        "th{text-align:left;padding-right:12px}.pics{display:flex;gap:12px;flex-wrap:wrap}"
        "img{max-height:520px;border:1px solid #ccc}figure{margin:0}</style>"
        f"<h1>{html.escape(title)}</h1><p>{passed} of {len(items)} passed.</p>{body}</html>"
    )

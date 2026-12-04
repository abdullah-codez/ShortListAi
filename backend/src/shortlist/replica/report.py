"""The HTML side-by-side report (M2-T6r; REVISED.md §2, §8): for each upload the original and the
replica pages next to each other, the page counts, the status and the lines that were not placed.
A person looks at it to say whether the replica is acceptable (Gate M2).

Images arrive as PNG bytes from the caller (`replica` can't import `compile`, which holds the PNG
encoder). Every string is HTML-escaped. An item passed with `pages=None` shows no page, only its
numbers: real resumes appear in a report only when the caller chooses to show them (SECURITY.md),
and ids of such items should be indices, not names. A line tolerance or SSIM figure may be shown but
is information, not a gate.
"""

import base64
import html
from collections.abc import Sequence
from dataclasses import dataclass

from shortlist.replica.score import ReplicaScore


@dataclass(frozen=True)
class PagePair:
    original: bytes | None  # PNG; None when that side has no such page
    replica: bytes | None


@dataclass(frozen=True)
class ReportItem:
    id: str
    status: str  # ready | needs_review | unsupported
    original_pages: int
    replica_pages: int | None
    missing: Sequence[str] = ()  # the lines that were not placed
    notes: Sequence[str] = ()
    pages: Sequence[PagePair] | None = None  # None: no pictures for this item
    score: ReplicaScore | None = None  # printed for information, not a gate


def _img(label: str, png: bytes | None) -> str:
    if png is None:
        return (
            f"<figure><div class=blank>no page</div>"
            f"<figcaption>{html.escape(label)}</figcaption></figure>"
        )
    data = base64.b64encode(png).decode("ascii")
    return (
        f'<figure><img alt="{html.escape(label)}" src="data:image/png;base64,{data}">'
        f"<figcaption>{html.escape(label)}</figcaption></figure>"
    )


def _cell(key: str, value: object) -> str:
    return f"<tr><th>{html.escape(key)}</th><td>{html.escape(str(value))}</td></tr>"


def _row(item: ReportItem) -> str:
    match = item.replica_pages == item.original_pages
    cells = [
        _cell("status", item.status), _cell("original pages", item.original_pages),
        _cell("replica pages", "-" if item.replica_pages is None else item.replica_pages),
        _cell("page count", "matches" if match else "differs"),
    ]  # fmt: skip
    if item.score is not None:
        s = item.score
        cells += [
            _cell("lines placed within tolerance %", s.lines_within_tol_pct),
            _cell("ssim min", s.ssim_min),
        ]
    missing = "".join(f"<li>{html.escape(m)}</li>" for m in item.missing)
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in item.notes)
    pictures = ""
    if item.pages is not None:
        pictures = "".join(
            '<div class="pics">'
            + _img(f"original, page {n}", pair.original)
            + _img(f"replica, page {n}", pair.replica)
            + "</div>"
            for n, pair in enumerate(item.pages, start=1)
        )
    return (
        f'<section class="{html.escape(item.status)}"><h2>{html.escape(item.id)} '
        f"<span>{html.escape(item.status)}</span></h2><table>{''.join(cells)}</table>"
        + (f"<h3>not placed</h3><ul>{missing}</ul>" if missing else "")
        + (f"<h3>notes</h3><ul>{notes}</ul>" if notes else "")
        + pictures
        + "</section>"
    )


def render_report(items: Sequence[ReportItem], title: str = "Replica report") -> str:
    ready = sum(i.status == "ready" for i in items)
    matching = sum(i.replica_pages == i.original_pages for i in items)
    body = "".join(_row(i) for i in items)
    return (
        "<!doctype html><html lang=en><meta charset=utf-8>"
        f"<title>{html.escape(title)}</title>"
        "<style>body{font:14px system-ui;margin:24px}section{border:1px solid #bbb;margin:16px 0;"
        "padding:12px;border-radius:6px}.ready h2 span{color:#0a7d2c}.needs_review h2 span,"
        ".unsupported h2 span{color:#b45f00}th{text-align:left;padding-right:12px}"
        ".pics{display:flex;gap:12px;flex-wrap:wrap;margin:8px 0}img{max-height:520px;"
        "border:1px solid #ccc}figure{margin:0}.blank{width:200px;height:260px;display:grid;"
        "place-items:center;border:1px dashed #999;color:#777}</style>"
        f"<h1>{html.escape(title)}</h1><p>{len(items)} items: {ready} ready, "
        f"{matching} with the original's page count.</p>{body}</html>"
    )

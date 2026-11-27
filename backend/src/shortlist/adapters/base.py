"""Shared adapter types (docs/DOCUMENT_MODEL.md → Adapters)."""

import re
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.models import ContentTree, StyleSpec

_MARKER = re.compile(r"%@(n|begin|end):([A-Za-z0-9_.\-]+)\s*$")


class UnsupportedStyle(ValueError):
    """The style asks for something this adapter can't render faithfully."""


class RenderedTex(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tex: str
    line_map: dict[str, tuple[int, int]]  # node id -> (first_line, last_line), 1-based
    # one-line node id -> (start, end) columns of its content on its marker line (D-56)
    spans: dict[str, tuple[int, int]] = {}


class Adapter(Protocol):
    id: str
    tier: str  # "A" (template family) or "generic"

    def render(self, tree: ContentTree, style: StyleSpec) -> RenderedTex: ...

    def assets(self, style: StyleSpec) -> dict[str, Path]: ...


def line_map(tex: str) -> dict[str, tuple[int, int]]:
    """Node id -> (first, last) line from the markers (rendering contract #1).

    `%@n:<id>` marks a one-line node; `%@begin:<id>` / `%@end:<id>` wrap a region. A marker that
    repeats or doesn't pair up is a rendering bug, so it raises.
    """
    out: dict[str, tuple[int, int]] = {}
    open_at: dict[str, int] = {}
    # split on newlines only: TeX doesn't end lines at form feeds or U+2028 (splitlines would).
    for number, line in enumerate(tex.split("\n"), start=1):
        m = _MARKER.search(line)
        if not m:
            continue
        kind, node_id = m.groups()
        if kind == "begin":
            if node_id in open_at or node_id in out:
                raise ValueError(f"marker for {node_id} repeats")
            open_at[node_id] = number
        elif kind == "end":
            if node_id not in open_at:
                raise ValueError(f"end marker for {node_id} without a begin")
            out[node_id] = (open_at.pop(node_id), number)
        else:
            if node_id in out or node_id in open_at:
                raise ValueError(f"marker for {node_id} repeats")
            out[node_id] = (number, number)
    if open_at:
        raise ValueError(f"unclosed markers: {sorted(open_at)}")
    return out

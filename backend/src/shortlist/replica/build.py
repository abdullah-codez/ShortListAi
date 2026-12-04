"""Building a Tier B replica from an uploaded PDF (M2-T6r; REVISED.md §2).

`build_tier_b` reads the content tree and the style (`content.py`, `style.py`), renders and
compiles the replica through the injected `compile_pdf`, and checks the page count. If the replica
runs to more pages than the original, it **tightens spacing and margins once and recompiles**: at
most two compiles per upload. Line positions are not matched (REVISED.md §2); the replica is
acceptable when it has the same page count, the same text and the same look.

Compiling is the compile worker's business, so `compile_pdf` and `pages_of` are injected (`replica`
can't import `compile`). Nothing here writes LaTeX: the adapter does, from the tree and the style.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.docmodel.pagemodel import PageModel
from shortlist.replica.content import ContentReport, Role, extract_content, inspect_lines
from shortlist.replica.errors import ReplicaUnsupported
from shortlist.replica.fontmap import Substitution
from shortlist.replica.style import extract_style

MAX_COMPILES = 2  # REVISED.md §2: one adjustment pass
SPACING_SCALE = 0.5  # gaps shrink to this share on the adjustment pass
SPREAD_SCALE = 0.95  # and the line spread by this much
MARGIN_SCALE = 0.8  # top and bottom margins by this much
LINE_SPREAD_MIN = 0.8  # StyleSpec bounds
MARGIN_MIN = 18.0

Status = Literal["ready", "needs_review"]


@dataclass
class TierBBuild:
    content: ContentReport
    tree: ContentTree | None = None
    style: StyleSpec | None = None
    substitutions: list[Substitution] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    original_pages: int = 0
    replica_pages: int | None = None
    replica_pdf: bytes | None = None
    compiles: int = 0
    adjusted: bool = False  # the one tightening pass was used
    missing: list[str] = field(default_factory=list)  # the text of the lines that were not placed

    @property
    def page_count_match(self) -> bool:
        return self.replica_pages == self.original_pages

    @property
    def font_substituted(self) -> bool:
        """A font that is not the original's widths (a `closest` choice): the user should look."""
        return any(s.match == "closest" for s in self.substitutions)

    @property
    def status(self) -> Status:
        """`ready` when all the text is placed, the page count matches and no font was swapped for
        a different one; else the user looks (REVISED.md §2)."""
        ok = (
            self.content.ok and self.tree is not None and self.page_count_match
            and not self.font_substituted
        )  # fmt: skip
        return "ready" if ok else "needs_review"

    @property
    def can_accept(self) -> bool:
        """A replica with every line placed can be accepted as it is; one that lost text can't."""
        return self.content.ok and self.tree is not None and self.replica_pdf is not None

    @property
    def reasons(self) -> list[str]:
        """Why the user is asked to look, in plain words."""
        out = []
        if not self.content.ok:
            out.append("some of the text could not be placed")
            out.extend(self.content.problems)  # e.g. "3 character(s) on the page are in no node"
        if self.replica_pages is not None and not self.page_count_match:
            out.append(
                f"the replica has {self.replica_pages} page(s); the original has "
                f"{self.original_pages}"
            )
        if self.font_substituted:
            out.append("a font was substituted")
        return out


def tighten(style: StyleSpec) -> StyleSpec:
    """The style with spacing and margins reduced (the one adjustment pass)."""
    data = style.model_dump(mode="json")
    for path in (
        ("spacing", "section_gap_pt"), ("spacing", "entry_gap_pt"), ("bullets", "item_sep_pt"),
        ("heading", "space_before_pt"), ("heading", "space_after_pt"),
    ):  # fmt: skip
        data[path[0]][path[1]] = round(data[path[0]][path[1]] * SPACING_SCALE, 2)
    spread = data["spacing"]["line_spread"] * SPREAD_SCALE
    data["spacing"]["line_spread"] = round(max(LINE_SPREAD_MIN, spread), 3)
    margins = data["page"]["margins_pt"]
    for side in ("top", "bottom"):
        margins[side] = round(max(MARGIN_MIN, margins[side] * MARGIN_SCALE), 1)
    return StyleSpec.model_validate(data)


def build_tier_b(
    model: PageModel,
    *,
    compile_pdf: Callable[[ContentTree, StyleSpec], bytes],
    pages_of: Callable[[bytes], int],
    overrides: Mapping[int, Role] | None = None,
) -> TierBBuild:
    """The replica of `model` and how well it fits. Raises whatever `compile_pdf` raises (a
    failing compile is a failed upload, never a guessed replica)."""
    content = extract_content(model, overrides)
    out = TierBBuild(content=content.report, original_pages=len(model.pages))
    if content.tree is None or not content.report.ok:
        # REPLICA_ENGINE.md flow: text that can't be placed goes straight to review with the
        # unplaced lines listed; a replica of a tree that lost text would only mislead.
        out.notes.append("some of the text could not be placed; no replica was built")
        lines = inspect_lines(model)
        out.missing = [lines[i].text for i in content.report.unplaced if i < len(lines)]
        return out
    try:
        styled = extract_style(model, content, overrides)
    except ReplicaUnsupported as exc:
        out.notes.append(str(exc))
        return out
    out.tree, out.style = content.tree, styled.style
    out.substitutions, out.notes = list(styled.substitutions), list(styled.notes)
    pdf = compile_pdf(out.tree, out.style)
    out.replica_pdf, out.replica_pages, out.compiles = pdf, pages_of(pdf), 1
    if out.replica_pages > out.original_pages:
        tighter = tighten(out.style)
        pdf2 = compile_pdf(out.tree, tighter)
        pages2 = pages_of(pdf2)
        out.compiles = MAX_COMPILES
        if pages2 < out.replica_pages:  # keep the adjustment only if it helped
            out.style, out.replica_pdf, out.replica_pages, out.adjusted = (
                tighter,
                pdf2,
                pages2,
                True,
            )
            out.notes.append("the spacing was tightened to keep the original page count")
    return out


__all__ = ["TierBBuild", "build_tier_b", "tighten"]

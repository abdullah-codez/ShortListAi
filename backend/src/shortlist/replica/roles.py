"""Settling ambiguous lines with a model (M2-T4; docs/REPLICA_ENGINE.md §3 step 3).

`settle_ambiguous` asks **once**, in one batch, for the lines the rules were unsure of (below
`CONFIDENT`). The model sees the page image and the numbered lines and returns `{line: role}`; it
never returns text. Its labels become `overrides` for `extract_content`, and the result is kept only
if the coverage gate still passes and nothing got worse. If the call fails, the error propagates:
no guessed roles stand in for a failed call (CLAUDE.md invariant 6); the caller decides whether to
keep the rules-only result and say so.

`replica` doesn't import `llm`: the caller injects `ask`, a function that runs the `replica_roles`
prompt (the worker builds it from `ModelPort`), and an optional `cache` keyed by the PDF's sha256 so
the same PDF costs one call, ever.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.pagemodel import PageModel
from shortlist.replica.content import (
    CONFIDENT,
    ContentResult,
    LineInfo,
    Role,
    extract_content,
    inspect_lines,
)

PROMPT_NAME = "replica_roles"
PROMPT_VERSION = 1  # the version this module's labels were checked against
MAX_ASKED = 60  # one batch is at most this many lines; more is a page this path won't help
SettledRole = Literal[
    "section_heading", "entry_row", "bullet", "bullet_cont", "skills_row", "paragraph", "other"
]


class RoleLabels(BaseModel):
    """The `replica_roles` output: line number -> role. No text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    labels: dict[int, SettledRole]


Ask = Callable[[dict[str, str], Sequence[bytes]], Awaitable[RoleLabels]]


class RoleCache(Protocol):
    """Labels by (pdf sha256, prompt version). Persisting them is the caller's job."""

    def get(self, key: str) -> RoleLabels | None: ...

    def put(self, key: str, labels: RoleLabels) -> None: ...


def render_lines(lines: Sequence[LineInfo]) -> str:
    """`[12] bullet: Built a thing`: every line, with the rules' guess."""
    return "\n".join(f"[{ln.index}] {ln.role.value}: {ln.text}" for ln in lines)


def cache_key(pdf_sha256: str) -> str:
    return f"{pdf_sha256}:{PROMPT_NAME}.v{PROMPT_VERSION}"


async def settle_ambiguous(
    model: PageModel,
    result: ContentResult,
    *,
    ask: Ask,
    images: Sequence[bytes],
    pdf_sha256: str,
    cache: RoleCache | None = None,
) -> ContentResult:
    """`result` with ambiguous lines settled by the model, or `result` itself when there are none,
    the model's labels change nothing, or they make the extraction worse."""
    asked = [i for i in result.report.ambiguous]
    if not asked or len(asked) > MAX_ASKED:
        return result
    key = cache_key(pdf_sha256)
    labels = cache.get(key) if cache else None
    if labels is None:
        lines = inspect_lines(model)
        labels = await ask(
            {
                "lines": render_lines(lines),
                "ask": ", ".join(str(i) for i in asked),
            },
            images,
        )
        if cache:
            cache.put(key, labels)
    overrides = _usable(labels, asked)
    if not overrides:
        return result
    settled = extract_content(model, overrides)
    return settled if _no_worse(result, settled) else result


def _usable(labels: RoleLabels, asked: Sequence[int]) -> Mapping[int, Role]:
    """Only the lines that were asked about, as `Role`s; anything else the model said is dropped."""
    return {i: Role(role) for i, role in labels.labels.items() if i in set(asked)}


def _no_worse(before: ContentResult, after: ContentResult) -> bool:
    """Keep the settled result only if it passes the gate (or `before` already failed it) and has
    no more unplaced lines."""
    if after.tree is None:
        return False
    if before.report.ok and not after.report.ok:
        return False
    return len(after.report.unplaced) <= len(before.report.unplaced)


__all__ = ["CONFIDENT", "Ask", "RoleCache", "RoleLabels", "cache_key", "settle_ambiguous"]

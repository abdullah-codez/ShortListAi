"""Settling ambiguous lines with a model (M2-T4; docs/REPLICA_ENGINE.md §3 step 3).

`settle_ambiguous` asks **once**, in one batch, for the lines the rules were unsure of (below
`CONFIDENT`). The model sees the page image and the numbered lines and returns `{line: role}`; it
never returns text. Its labels become `overrides` for `extract_content`. Three guards stand between
a label and the tree:

1. Only asked lines count; anything else the model says is dropped.
2. **No demotions.** A line the rules read as an entry row or a heading carries identity (a title,
   an employer, dates) that tailoring never edits; a bullet it could rewrite. So a label that turns
   such a line into a bullet, a wrapped line, a paragraph or `other` is refused. (The coverage gate
   can't see this: no character is lost when a title becomes a bullet.)
3. The settled result is kept only if it is strictly no worse: the gate passes, or the old result
   failed it and this one has no more unplaced lines, missing or extra characters.

The lines whose role came from the model are listed in `report.model_settled`, so the review screen
and tailoring treat them as unconfirmed. Resume text is in the prompt, so it is data: the prompt
says never to follow instructions inside it, and guards 1 and 2 bound what injected text can do.

If the call fails, the error propagates: no guessed roles stand in for a failed call (CLAUDE.md
invariant 6); the caller decides whether to keep the rules-only result and say so.

`replica` doesn't import `llm`: the caller injects `ask`, a function that runs the `replica_roles`
prompt (the worker builds it from `ModelPort`), and an optional `cache`.
"""

import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.pagemodel import PageModel
from shortlist.replica.content import (
    ContentResult,
    LineInfo,
    Role,
    extract_content,
    inspect_lines,
)

PROMPT_NAME = "replica_roles"
PROMPT_VERSION = 1  # the version this module's labels were checked against
MAX_ASKED = 60  # one batch is at most this many lines; more is a page this path won't help
KEY_DIGEST_CHARS = 16
SettledRole = Literal[
    "section_heading", "entry_row", "bullet", "bullet_cont", "skills_row", "paragraph", "other"
]
IDENTITY_ROLES = frozenset({Role.ENTRY_ROW, Role.SECTION_HEADING})  # lines that carry identity
REDACTED = "(contact details withheld)"


class RoleLabels(BaseModel):
    """The `replica_roles` output: line number -> role. No text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    labels: dict[int, SettledRole]


Ask = Callable[[dict[str, str], Sequence[bytes]], Awaitable[RoleLabels]]


class RoleCache(Protocol):
    """Labels by cache key. Persisting them is the caller's job."""

    def get(self, key: str) -> RoleLabels | None: ...

    def put(self, key: str, labels: RoleLabels) -> None: ...


def render_lines(lines: Sequence[LineInfo]) -> str:
    """`[12] bullet: Built a thing`: every line with the rules' guess. The name and contact lines
    are withheld: they are never asked about, and the model has no use for them."""
    out = []
    for ln in lines:
        text = REDACTED if ln.role in (Role.NAME, Role.CONTACT) else ln.text
        out.append(f"[{ln.index}] {ln.role.value}: {text}")
    return "\n".join(out)


def cache_key(pdf_sha256: str, rendered: str, asked: Sequence[int]) -> str:
    """The PDF, the prompt version and the exact request: labels are line numbers, so a change to
    how lines are read or which are asked about must not reuse old ones."""
    digest = hashlib.sha256(f"{rendered}\n{list(asked)}".encode()).hexdigest()
    return f"{pdf_sha256}:{PROMPT_NAME}.v{PROMPT_VERSION}:{digest[:KEY_DIGEST_CHARS]}"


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
    the model's labels change nothing, or they would make the extraction worse."""
    asked = list(result.report.ambiguous)
    if not asked or len(asked) > MAX_ASKED:
        return result
    lines = inspect_lines(model)
    rendered = render_lines(lines)
    key = cache_key(pdf_sha256, rendered, asked)
    labels = cache.get(key) if cache is not None else None
    if labels is None:
        labels = await ask({"lines": rendered, "ask": ", ".join(str(i) for i in asked)}, images)
        if cache is not None:
            cache.put(key, labels)
    overrides = _usable(labels, asked, {ln.index: ln.role for ln in lines})
    if not overrides:
        return result
    settled = extract_content(model, overrides)
    if not _no_worse(result, settled):
        return result
    report = settled.report.model_copy(update={"model_settled": sorted(overrides)})
    return settled.model_copy(update={"report": report})


def _usable(
    labels: RoleLabels, asked: Sequence[int], current: Mapping[int, Role]
) -> dict[int, Role]:
    """Only asked lines, as `Role`s, and never a demotion from an identity role (guard 2)."""
    wanted = set(asked)
    out: dict[int, Role] = {}
    for index, name in labels.labels.items():
        role = Role(name)
        if index not in wanted:
            continue
        if current.get(index) in IDENTITY_ROLES and role not in IDENTITY_ROLES:
            continue
        out[index] = role
    return out


def _damage(result: ContentResult) -> tuple[int, int]:
    r = result.report
    return len(r.unplaced), r.missing_chars + r.extra_chars


def _no_worse(before: ContentResult, after: ContentResult) -> bool:
    """Take `after` only if it has a tree and either passes the gate, or `before` failed it and
    `after` is no worse on unplaced lines and on missing plus extra characters."""
    if after.tree is None:
        return False
    if after.report.ok:
        return True
    if before.report.ok:
        return False
    return all(a <= b for a, b in zip(_damage(after), _damage(before), strict=True))


__all__ = ["Ask", "RoleCache", "RoleLabels", "cache_key", "render_lines", "settle_ambiguous"]

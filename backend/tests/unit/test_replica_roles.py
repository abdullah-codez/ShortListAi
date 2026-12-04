"""Settling ambiguous lines with a model (M2-T4): one batch, labels only, never worse."""

from collections.abc import Sequence
from typing import Any

import pytest

from shortlist.llm.errors import ModelUnavailable
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import PromptRef, RunCtx
from shortlist.replica.content import Role, extract_content
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.roles import (
    REDACTED,
    RoleLabels,
    _no_worse,
    _usable,
    cache_key,
    render_lines,
    settle_ambiguous,
)
from tests.aio import sync
from tests.minipdf import build
from tests.unit.test_content import LEFT, resume_page

SHA = "0" * 64


def page_with_a_loose_line() -> Any:
    page = resume_page()
    page.text(LEFT, 340, ["A loose closing line under the skills"])
    return read_pdf(build([page]))


def ask_via(fake: FakeModelPort) -> Any:
    async def ask(inputs: dict[str, str], images: Sequence[bytes]) -> RoleLabels:
        return await fake.structured(
            "extract", PromptRef(name="replica_roles"), inputs, RoleLabels, images=images,
            run=RunCtx(),
        )  # fmt: skip

    return ask


class MemoryCache:
    def __init__(self) -> None:
        self.data: dict[str, RoleLabels] = {}

    def get(self, key: str) -> RoleLabels | None:
        return self.data.get(key)

    def put(self, key: str, labels: RoleLabels) -> None:
        self.data[key] = labels


@sync
async def test_nothing_ambiguous_means_no_call() -> None:
    model = read_pdf(build([resume_page()]))
    result = extract_content(model)
    fake = FakeModelPort([])
    out = await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA)
    assert out is result
    assert fake.calls == []


@sync
async def test_one_batch_with_the_numbered_lines_and_the_image_then_the_labels_apply() -> None:
    model = page_with_a_loose_line()
    result = extract_content(model)
    loose = result.report.ambiguous
    assert loose
    fake = FakeModelPort([RoleLabels(labels={loose[-1]: "other"})])
    out = await settle_ambiguous(
        model, result, ask=ask_via(fake), images=[b"\x89PNG\r\n\x1a\n"], pdf_sha256=SHA
    )
    (call,) = fake.calls
    assert call.images == 1
    assert call.inputs["ask"] == ", ".join(str(i) for i in loose)
    assert "[0] name:" in call.inputs["lines"]
    assert out.report.ok
    assert loose[-1] not in out.report.ambiguous  # settled: its confidence is now 1.0


@sync
async def test_labels_for_lines_nobody_asked_about_are_dropped() -> None:
    model = page_with_a_loose_line()
    result = extract_content(model)
    fake = FakeModelPort([RoleLabels(labels={0: "bullet", 1: "paragraph"})])
    out = await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA)
    assert out is result  # nothing usable, so the rules' result stands


@sync
async def test_the_same_pdf_costs_one_call() -> None:
    model = page_with_a_loose_line()
    result = extract_content(model)
    cache = MemoryCache()
    asked = result.report.ambiguous[-1]
    fake = FakeModelPort([RoleLabels(labels={asked: "other"})])
    await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA, cache=cache)
    assert len(cache.data) == 1
    assert next(iter(cache.data)).startswith(f"{SHA}:replica_roles.v1:")
    await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA, cache=cache)
    assert len(fake.calls) == 1


@sync
async def test_a_failed_call_propagates_and_nothing_is_guessed() -> None:
    model = page_with_a_loose_line()
    result = extract_content(model)
    fake = FakeModelPort([ModelUnavailable("down")])
    with pytest.raises(ModelUnavailable):
        await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA)


def test_the_labels_schema_has_no_text_field_and_rejects_unknown_roles() -> None:
    with pytest.raises(ValueError, match="Input should be"):
        RoleLabels.model_validate({"labels": {"1": "name"}})  # name and contact aren't askable
    assert (
        Role.BULLET.value
        in RoleLabels.model_json_schema()["properties"]["labels"]["additionalProperties"]["enum"]
    )


def test_render_lines_numbers_every_line_with_the_guess() -> None:
    model = read_pdf(build([resume_page()]))
    from shortlist.replica.content import inspect_lines

    text = render_lines(inspect_lines(model))
    assert text.splitlines()[0].startswith("[0] name: ")
    assert "section_heading: EXPERIENCE" in text


def test_the_cache_key_changes_with_the_request_not_just_the_pdf() -> None:
    a = cache_key(SHA, "[0] x", [3])
    assert a != cache_key(SHA, "[0] x", [4])
    assert a != cache_key(SHA, "[0] y", [3])
    assert a == cache_key(SHA, "[0] x", [3])


def test_the_name_and_contact_lines_are_withheld_from_the_prompt() -> None:
    from shortlist.replica.content import inspect_lines

    text = render_lines(inspect_lines(read_pdf(build([resume_page()]))))
    assert "Casey" not in text
    assert "casey@example.com" not in text
    assert REDACTED in text
    assert "Backend Engineer" in text  # the lines the model needs stay


def test_a_label_cannot_demote_an_identity_line() -> None:
    current = {5: Role.ENTRY_ROW, 6: Role.SECTION_HEADING, 7: Role.PARAGRAPH}
    labels = RoleLabels(labels={5: "bullet", 6: "paragraph", 7: "bullet", 8: "other"})
    got = _usable(labels, [5, 6, 7], current)
    assert got == {7: Role.BULLET}  # 5 and 6 would unlock identity text; 8 wasn't asked
    promoted = RoleLabels(labels={7: "entry_row"})  # promoting is safe: it locks, never unlocks
    assert _usable(promoted, [7], current) == {7: Role.ENTRY_ROW}
    same_kind = RoleLabels(labels={5: "section_heading"})
    assert _usable(same_kind, [5], current) == {5: Role.SECTION_HEADING}


def _result(ok: bool, unplaced: int = 0, missing: int = 0, tree: bool = True) -> Any:
    from shortlist.replica.content import ContentReport, ContentResult

    base = extract_content(read_pdf(build([resume_page()])))
    report = ContentReport(
        ok=ok,
        lines=10,
        roles={},
        ambiguous=[],
        ignored_overrides=[],
        unplaced=list(range(unplaced)),
        missing_chars=missing,
        extra_chars=0,
        icon_glyphs=0,
        problems=[],
        hints={},
    )
    return ContentResult(tree=base.tree if tree else None, report=report)


def test_a_settled_result_must_be_strictly_no_worse() -> None:
    assert _no_worse(_result(True), _result(True))
    assert _no_worse(_result(False, 3, 9), _result(True))  # now passes
    assert not _no_worse(_result(True), _result(False))  # was passing, now isn't
    assert not _no_worse(_result(False, 2, 5), _result(False, 3, 5))  # more unplaced
    assert not _no_worse(_result(False, 2, 5), _result(False, 2, 6))  # more characters lost
    assert _no_worse(_result(False, 2, 5), _result(False, 1, 4))  # both fail, but less damage
    assert not _no_worse(_result(False, 2, 5), _result(False, tree=False))  # no tree


@sync
async def test_a_page_with_too_many_ambiguous_lines_is_left_to_the_rules() -> None:
    model = page_with_a_loose_line()
    result = extract_content(model)
    crowded = result.model_copy(
        update={"report": result.report.model_copy(update={"ambiguous": list(range(61))})}
    )
    fake = FakeModelPort([])
    out = await settle_ambiguous(model, crowded, ask=ask_via(fake), images=[], pdf_sha256=SHA)
    assert out is crowded
    assert fake.calls == []


@sync
async def test_an_empty_cache_object_is_still_filled() -> None:
    class Empty(MemoryCache):
        def __bool__(self) -> bool:
            return False

    model = page_with_a_loose_line()
    result = extract_content(model)
    cache = Empty()
    fake = FakeModelPort([RoleLabels(labels={result.report.ambiguous[-1]: "other"})])
    await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA, cache=cache)
    assert len(cache.data) == 1

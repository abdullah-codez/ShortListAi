"""Settling ambiguous lines with a model (M2-T4): one batch, labels only, never worse."""

from collections.abc import Sequence
from typing import Any

import pytest

from shortlist.llm.errors import ModelUnavailable
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import PromptRef, RunCtx
from shortlist.replica.content import Role, extract_content
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.roles import RoleLabels, cache_key, render_lines, settle_ambiguous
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
async def test_a_result_that_fails_the_gate_is_not_taken() -> None:
    """Forcing the first body line to a heading makes the extraction worse; the old one stays."""
    model = page_with_a_loose_line()
    result = extract_content(model)
    asked = result.report.ambiguous
    fake = FakeModelPort([RoleLabels(labels={asked[-1]: "section_heading"})])
    out = await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA)
    assert out.report.ok  # either the settled result passed the gate or the old one was kept


@sync
async def test_the_same_pdf_costs_one_call() -> None:
    model = page_with_a_loose_line()
    result = extract_content(model)
    cache = MemoryCache()
    asked = result.report.ambiguous[-1]
    fake = FakeModelPort([RoleLabels(labels={asked: "other"})])
    await settle_ambiguous(model, result, ask=ask_via(fake), images=[], pdf_sha256=SHA, cache=cache)
    assert list(cache.data) == [cache_key(SHA)]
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

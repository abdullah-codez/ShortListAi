"""DeepSeekPort against a mocked HTTP transport (M2-T4): no network, no real key."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from shortlist.config import Settings
from shortlist.llm.budget import Budget
from shortlist.llm.calls import CallRecord
from shortlist.llm.deepseek import DeepSeekPort
from shortlist.llm.errors import BudgetExceeded, InvalidOutput, ModelUnavailable
from shortlist.llm.port import PromptRef, RunCtx
from shortlist.replica.roles import RoleLabels
from tests.aio import sync

PROMPT = PromptRef(name="replica_roles")
INPUTS = {"lines": "[0] other: A line", "ask": "0"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 8
GOOD = json.dumps({"labels": {"3": "bullet"}})


class Tiny(BaseModel):
    answer: int


def settings(**kw: Any) -> Settings:
    base: dict[str, Any] = {"deepseek_api_key": SecretStr("test-key"), "_env_file": None}
    return Settings(**{**base, **kw})


def reply(content: str, **usage: int) -> httpx.Response:
    body = {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1000, "prompt_cache_hit_tokens": 200,
                  "prompt_cache_miss_tokens": 800, "completion_tokens": 50, **usage},
    }  # fmt: skip
    return httpx.Response(200, json=body)


class Harness:
    def __init__(self, handler: Callable[[httpx.Request], httpx.Response], **kw: Any) -> None:
        self.requests: list[dict[str, Any]] = []
        self.headers: list[httpx.Headers] = []
        self.records: list[CallRecord] = []
        self.sleeps: list[float] = []

        def wrapped(request: httpx.Request) -> httpx.Response:
            self.requests.append(json.loads(request.content))
            self.headers.append(request.headers)
            return handler(request)

        async def record(call: CallRecord) -> None:
            self.records.append(call)

        async def sleep(seconds: float) -> None:
            self.sleeps.append(seconds)

        self.port = DeepSeekPort(
            settings(**kw), client=httpx.AsyncClient(transport=httpx.MockTransport(wrapped)),
            record=record, sleep=sleep,
        )  # fmt: skip

    async def ask(self, run: RunCtx | None = None, **kw: Any) -> RoleLabels:
        return await self.port.structured(
            "extract", PROMPT, INPUTS, RoleLabels, run=run or RunCtx(), **kw
        )


@sync
async def test_a_good_reply_is_validated_and_the_request_has_the_documented_shape() -> None:
    h = Harness(lambda r: reply(GOOD))
    out = await h.ask()
    assert out.labels == {3: "bullet"}
    body = h.requests[0]
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert body["stream"] is False
    assert body["messages"][0]["role"] == "system"
    assert "json" in body["messages"][0]["content"].lower()  # DeepSeek's JSON mode needs the word
    assert "[ask]\n0" in body["messages"][1]["content"]
    assert h.headers[0]["authorization"] == "Bearer test-key"


@sync
async def test_images_go_as_base64_image_parts_and_only_to_a_vision_model() -> None:
    h = Harness(lambda r: reply(GOOD))
    await h.ask(images=[PNG])
    parts = h.requests[0]["messages"][1]["content"]
    assert parts[0]["type"] == "text"
    assert parts[1]["type"] == "image_url"
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    flash_only = Harness(lambda r: reply(GOOD), model_extract="deepseek-v4-pro")
    with pytest.raises(ValueError, match="doesn't accept images"):
        await flash_only.ask(images=[PNG])
    with pytest.raises(ValueError, match="PNG"):
        await h.ask(images=[b"not a png"])


@sync
async def test_an_invalid_reply_gets_one_repair_that_names_the_problem_not_the_reply() -> None:
    replies = iter([reply('{"labels": {"3": "dancing"}}'), reply(GOOD)])
    h = Harness(lambda r: next(replies))
    assert (await h.ask()).labels == {3: "bullet"}
    repair = h.requests[1]["messages"][-1]["content"]
    assert "invalid" in repair
    assert "labels" in repair  # where it went wrong
    for message in h.requests[1]["messages"]:  # the reply may hold resume text: never repeated
        assert "dancing" not in json.dumps(message)
    assert [m["role"] for m in h.requests[1]["messages"]] == ["system", "user", "user"]
    assert len(h.records) == 2


@sync
async def test_two_invalid_replies_raise_invalid_output() -> None:
    h = Harness(lambda r: reply("not json"))
    with pytest.raises(InvalidOutput):
        await h.ask()
    assert len(h.requests) == 2  # the first try and one repair, no more


@sync
async def test_a_blank_reply_is_treated_as_invalid() -> None:
    replies = iter([reply("   "), reply(GOOD)])
    h = Harness(lambda r: next(replies))
    assert (await h.ask()).labels == {3: "bullet"}
    assert "empty" in h.requests[1]["messages"][-1]["content"]


@sync
async def test_transient_failures_retry_with_the_documented_backoff() -> None:
    answers = iter([httpx.Response(429), httpx.Response(503), reply(GOOD)])
    h = Harness(lambda r: next(answers))
    assert (await h.ask()).labels == {3: "bullet"}
    assert len(h.requests) == 3
    assert 0.75 <= h.sleeps[0] <= 1.25
    assert 3.0 <= h.sleeps[1] <= 5.0
    assert [r.error_code for r in h.records] == ["http_429", "http_503", None]


@sync
async def test_retries_stop_after_two_and_raise_model_unavailable() -> None:
    h = Harness(lambda r: httpx.Response(500))
    with pytest.raises(ModelUnavailable):
        await h.ask()
    assert len(h.requests) == 3


@sync
async def test_a_timeout_is_retried_like_a_transport_error() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("slow")
        return reply(GOOD)

    h = Harness(handler)
    assert (await h.ask()).labels == {3: "bullet"}
    assert h.records[0].error_code == "timeout"


@pytest.mark.parametrize("status", [400, 401, 402, 422])
@sync
async def test_a_refused_request_is_not_retried(status: int) -> None:
    h = Harness(lambda r: httpx.Response(status))
    with pytest.raises(ModelUnavailable, match=f"http_{status}"):
        await h.ask()
    assert len(h.requests) == 1


@sync
async def test_a_missing_key_fails_before_any_request() -> None:
    h = Harness(lambda r: reply(GOOD), deepseek_api_key=None)
    with pytest.raises(ModelUnavailable, match="DEEPSEEK_API_KEY"):
        await h.ask()
    assert h.requests == []


@sync
async def test_every_attempt_is_recorded_with_metadata_only_and_priced() -> None:
    h = Harness(lambda r: reply(GOOD))
    await h.ask()
    (rec,) = h.records
    assert (rec.role, rec.model, rec.prompt_name, rec.prompt_version) == (
        "extract", "deepseek-flash", "replica_roles", 1,
    )  # fmt: skip
    assert (rec.tokens_in, rec.tokens_cached, rec.tokens_out) == (1000, 200, 50)
    assert rec.cost_usd is not None
    assert rec.cost_usd > 0
    assert rec.ok
    dumped = repr(rec)
    assert "A line" not in dumped
    assert GOOD not in dumped


@sync
async def test_the_budget_is_charged_and_enforced() -> None:
    h = Harness(lambda r: reply(GOOD))
    budget = Budget(max_calls=1, max_output_tokens=12_000, max_cost_usd=1.0)
    run = RunCtx(budget=budget)
    await h.ask(run)
    assert (budget.calls, budget.output_tokens) == (1, 50)
    with pytest.raises(BudgetExceeded):
        await h.ask(run)
    assert len(h.requests) == 1  # the second call never left


@sync
async def test_a_prompt_for_another_role_is_refused() -> None:
    h = Harness(lambda r: reply(GOOD))
    from shortlist.llm.prompts import PromptError

    with pytest.raises(PromptError, match="not verify"):
        await h.port.structured("verify", PROMPT, INPUTS, RoleLabels, run=RunCtx())


@sync
async def test_thinking_is_off_unless_configured() -> None:
    h = Harness(lambda r: reply(GOOD), llm_thinking=True)
    await h.ask()
    assert h.requests[0]["thinking"] == {"type": "enabled"}


@sync
async def test_a_reply_in_an_unexpected_shape_is_model_unavailable_and_recorded() -> None:
    h = Harness(lambda r: httpx.Response(200, json={"nothing": "here"}))
    with pytest.raises(ModelUnavailable, match="expected shape"):
        await h.ask()
    assert [r.error_code for r in h.records] == ["bad_response"]


@sync
async def test_a_reply_with_no_usage_still_counts_as_a_call() -> None:
    body = {"choices": [{"message": {"content": GOOD}, "finish_reason": "stop"}]}
    h = Harness(lambda r: httpx.Response(200, json=body))
    budget = Budget(max_calls=3, max_output_tokens=12_000, max_cost_usd=1.0)
    await h.ask(RunCtx(budget=budget))
    assert budget.calls == 1
    assert h.records[0].tokens_out is None
    assert h.records[0].cost_usd is None


@sync
async def test_a_model_with_no_price_is_refused_before_any_paid_call() -> None:
    from shortlist.config import ConfigError

    h = Harness(lambda r: reply(GOOD), model_extract="some-unpriced-model")
    with pytest.raises(ConfigError, match="no price"):
        await h.ask()
    assert h.requests == []


@sync
async def test_a_prompt_written_for_another_schema_is_refused() -> None:
    from shortlist.llm.prompts import PromptError

    h = Harness(lambda r: reply('{"answer": 1}'))
    with pytest.raises(PromptError, match="written for RoleLabels"):
        await h.port.structured("extract", PROMPT, INPUTS, Tiny, run=RunCtx())
    assert h.requests == []


@sync
async def test_a_failing_recorder_does_not_discard_a_paid_reply() -> None:
    port_records: list[int] = []

    async def broken(call: CallRecord) -> None:
        port_records.append(1)
        raise RuntimeError("database is down")

    h = Harness(lambda r: reply(GOOD))
    h.port._record = broken
    assert (await h.ask()).labels == {3: "bullet"}
    assert port_records == [1]


@sync
async def test_the_key_never_appears_in_errors_or_records() -> None:
    h = Harness(lambda r: httpx.Response(401))
    with pytest.raises(ModelUnavailable) as info:
        await h.ask()
    assert "test-key" not in str(info.value)
    assert all("test-key" not in repr(r) for r in h.records)


@sync
async def test_the_owned_client_is_created_once_and_closed() -> None:
    port = DeepSeekPort(settings())
    first = port._http()
    assert port._http() is first
    await port.aclose()
    assert first.is_closed

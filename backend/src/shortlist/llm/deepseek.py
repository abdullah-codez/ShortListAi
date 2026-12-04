"""DeepSeek provider for ModelPort (docs/LLM.md → ModelPort; M2-T4).

Request shape, verified against https://api-docs.deepseek.com on 2026-12-04: OpenAI-format
`POST {base}/chat/completions`, bearer auth, `response_format {"type": "json_object"}` (the prompt
must say "json" and show the shape), images as `image_url` parts with a base64 data URL (only
`deepseek-flash` accepts them), thinking switched by `{"thinking": {"type": "enabled|disabled"}}`.
Usage comes back as `prompt_cache_hit_tokens`, `prompt_cache_miss_tokens`, `completion_tokens`.

Behaviour: one repair retry when the reply doesn't validate (the message names where the reply was
wrong and never repeats it: it may hold resume text), two backed-off retries on transport errors
(timeouts, 408, 429, 5xx), then `ModelUnavailable`. Every HTTP attempt is recorded in `llm_calls`
(metadata only); a reply counts as one call against the run's budget. A failure to record is logged
and does not discard a paid reply. Prompt text and replies are never logged.
"""

import asyncio
import base64
import json
import random
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import httpx
from pydantic import ValidationError

from shortlist.config import ConfigError, Settings
from shortlist.llm.calls import CallRecord, Recorder, no_record
from shortlist.llm.cost import call_cost, prices
from shortlist.llm.errors import InvalidOutput, ModelUnavailable
from shortlist.llm.port import PromptRef, Role, RunCtx, T
from shortlist.llm.profiles import profile_for
from shortlist.llm.prompts import Prompt, PromptError, load_prompt
from shortlist.logs import get_logger

log = get_logger(__name__)

TRANSPORT_RETRIES = 2  # docs/LLM.md: retry 2 times with jittered backoff
BACKOFF_S = (1.0, 4.0)  # docs/LLM.md
JITTER = 0.25  # +- share of each delay
RETRY_STATUS = frozenset({408, 429, 500, 502, 503, 504})  # DeepSeek error codes page, 2026-12-04
REPAIR_ATTEMPTS = 1  # docs/LLM.md: one repair retry on a validation failure
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
ERROR_ITEMS = 5  # validation problems named in a repair message

Sleep = Callable[[float], Awaitable[None]]


def _problems(exc: ValidationError) -> str:
    """Where the reply was wrong, with no echo of its content (it may hold resume text)."""
    items = [f"{'.'.join(str(p) for p in e['loc']) or 'root'}: {e['msg']}" for e in exc.errors()]
    return "; ".join(items[:ERROR_ITEMS])


def _usage(usage: Mapping[str, Any]) -> tuple[int, int, int, int] | None:
    """(prompt tokens, cache-hit tokens, cache-miss tokens, completion tokens), or None when the
    provider's usage block is missing or malformed."""
    try:
        hit = int(usage.get("prompt_cache_hit_tokens") or 0)
        prompt = int(usage.get("prompt_tokens") or 0)
        miss = int(usage.get("prompt_cache_miss_tokens", max(prompt - hit, 0)) or 0)
        out = int(usage["completion_tokens"])
    except (KeyError, TypeError, ValueError):
        return None
    return prompt, hit, miss, out


class DeepSeekPort:
    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.AsyncClient | None = None,
        record: Recorder = no_record,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._settings = settings
        self._client = client
        self._owns_client = client is None
        self._record = record
        self._sleep = sleep

    async def aclose(self) -> None:
        """Close the HTTP client this port created (an injected one is the caller's)."""
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._settings.llm_timeout_s)
        return self._client

    async def structured(
        self,
        role: Role,
        prompt: PromptRef,
        inputs: Mapping[str, str],
        schema: type[T],
        *,
        images: Sequence[bytes] = (),
        run: RunCtx,
    ) -> T:
        spec = load_prompt(prompt)
        if spec.role != role:
            raise PromptError(f"{spec.name} is a {spec.role} prompt, not {role}")
        if spec.schema_name != schema.__name__:
            raise PromptError(
                f"{spec.name} is written for {spec.schema_name}, not {schema.__name__}"
            )
        model = self._settings.model_for(role)
        if model not in prices().models:  # before a paid call, never after it
            raise ConfigError(f"model {model!r} has no price in llm/prices.yaml")
        if images and not profile_for(model).vision:
            raise ValueError(f"{model} doesn't accept images")
        messages = self._messages(spec, inputs, schema, images)
        problem = ""
        for attempt in range(1 + REPAIR_ATTEMPTS):
            sent = messages
            if problem:  # the original request plus where the last reply went wrong
                sent = [
                    *messages,
                    {
                        "role": "user",
                        "content": f"Your previous reply was invalid ({problem}). Reply again "
                        "with only the corrected json object.",
                    },
                ]
            content = await self._complete(model, spec, sent, run)
            try:
                return schema.model_validate_json(content)
            except ValidationError as exc:
                problem = _problems(exc) if content.strip() else "the reply was empty"
                log.warning(
                    "llm.invalid_output", prompt=spec.name, attempt=attempt + 1,
                    run_id=str(run.run_id),
                )  # fmt: skip
        raise InvalidOutput(f"{spec.name}: the reply didn't match the schema")

    # ------------------------------------------------------------------ request

    def _messages(
        self, spec: Prompt, inputs: Mapping[str, str], schema: type[T], images: Sequence[bytes]
    ) -> list[dict[str, Any]]:
        shape = json.dumps(schema.model_json_schema(), separators=(",", ":"))
        system = (
            f"{spec.text}\n\nReply with a single json object that validates against this JSON "
            f"schema, and nothing else:\n{shape}"
        )
        text = spec.render(dict(inputs))
        user: Any = text
        if images:
            parts: list[dict[str, Any]] = [{"type": "text", "text": text}]
            for image in images:
                if not image.startswith(PNG_MAGIC):
                    raise ValueError("images must be PNG")
                url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
                parts.append({"type": "image_url", "image_url": {"url": url, "detail": "high"}})
            user = parts
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def _body(self, model: str, spec: Prompt, messages: list[dict[str, Any]]) -> dict[str, Any]:
        thinking = spec.thinking or self._settings.llm_thinking
        return {
            "model": model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "max_tokens": spec.max_output_tokens,
            "temperature": 0,
            "stream": False,
            "thinking": {"type": "enabled" if thinking else "disabled"},
        }

    # ------------------------------------------------------------------ transport

    async def _complete(
        self, model: str, spec: Prompt, messages: list[dict[str, Any]], run: RunCtx
    ) -> str:
        try:
            key = self._settings.require_deepseek_key()
        except ConfigError as exc:
            raise ModelUnavailable(str(exc)) from exc
        body = self._body(model, spec, messages)
        url = f"{self._settings.deepseek_base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        code: str | None = None
        for attempt in range(1 + TRANSPORT_RETRIES):
            if run.budget is not None:
                run.budget.check(spec.max_output_tokens)
            started = time.monotonic()
            try:
                response = await self._http().post(url, json=body, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                code = "timeout" if isinstance(exc, httpx.TimeoutException) else "transport"
                await self._note(model, spec, run, started, ok=False, code=code)
            else:
                if response.status_code == httpx.codes.OK:
                    return await self._read(model, spec, run, started, response)
                code = f"http_{response.status_code}"
                await self._note(model, spec, run, started, ok=False, code=code)
                if response.status_code not in RETRY_STATUS:
                    raise ModelUnavailable(f"the provider refused the request ({code})")
            log.warning(
                "llm.retry", code=code, attempt=attempt + 1, prompt=spec.name,
                run_id=str(run.run_id),
            )  # fmt: skip
            if attempt < TRANSPORT_RETRIES:
                delay = BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)]
                await self._sleep(delay * (1 + random.uniform(-JITTER, JITTER)))  # noqa: S311
        raise ModelUnavailable(f"the provider kept failing ({code})")

    async def _read(
        self, model: str, spec: Prompt, run: RunCtx, started: float, response: httpx.Response
    ) -> str:
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            await self._note(model, spec, run, started, ok=False, code="bad_response")
            raise ModelUnavailable("the provider's reply wasn't in the expected shape") from exc
        await self._note(model, spec, run, started, ok=True, code=None, usage=usage)
        return str(content)

    async def _note(
        self,
        model: str,
        spec: Prompt,
        run: RunCtx,
        started: float,
        *,
        ok: bool,
        code: str | None,
        usage: Mapping[str, Any] | None = None,
    ) -> None:
        tokens_in = tokens_hit = tokens_out = cost = None
        parsed = _usage(usage) if usage else None
        if parsed is not None:
            tokens_in, tokens_hit, miss, tokens_out = parsed
            cost = call_cost(model, tokens_hit=tokens_hit, tokens_miss=miss, tokens_out=tokens_out)
        elif ok:
            log.warning("llm.no_usage", prompt=spec.name, run_id=str(run.run_id))
        if ok and run.budget is not None:  # a reply is one call, with or without a usage block
            run.budget.charge(tokens_out or 0, cost or 0.0)
        record = CallRecord(
            role=spec.role, model=model, prompt_name=spec.name, prompt_version=spec.version,
            tokens_in=tokens_in, tokens_cached=tokens_hit, tokens_out=tokens_out, cost_usd=cost,
            latency_ms=int((time.monotonic() - started) * 1000), ok=ok, error_code=code,
            run_id=run.run_id, resume_id=run.resume_id,
        )  # fmt: skip
        try:
            await self._record(record)
        except Exception as exc:  # noqa: BLE001 - metadata must not discard a paid reply
            log.error("llm.record_failed", error=type(exc).__name__, run_id=str(run.run_id))

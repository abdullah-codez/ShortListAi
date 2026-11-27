import re
import time
import json
import logging
import threading
from typing import Dict, Any, Optional
from openai import OpenAI, RateLimitError, APIConnectionError, APITimeoutError

from backend.config import settings

logger = logging.getLogger(__name__)

# Timeout per LLM call (seconds)
DEFAULT_TIMEOUT = 90.0

def _extract_json(raw: str) -> Optional[Dict[str, Any]]:
    """Robustly extract and parse JSON from model output."""
    if not raw:
        return None
    s = raw.strip()

    # Strip markdown fences if present
    if s.startswith("```json"):
        s = s[7:]
    elif s.startswith("```"):
        s = s[3:]
    if s.endswith("```"):
        s = s[:-3]
    s = s.strip()

    # Direct JSON parse attempt
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass

    # Helper to strip single-line // comments (preserving http:// and https://)
    def clean_comments_and_trailing(text: str) -> str:
        lines = []
        for line in text.splitlines():
            idx = line.find("//")
            if idx != -1:
                prefix = line[:idx]
                if prefix.count('"') % 2 == 0 and not prefix.endswith(":"):
                    line = prefix
            lines.append(line)
        cleaned = "\n".join(lines)
        return re.sub(r',\s*([\}\]])', r'\1', cleaned)

    # Clean comments and trailing commas
    try:
        return json.loads(clean_comments_and_trailing(s))
    except json.JSONDecodeError:
        pass

    # Find outermost { ... } block
    start = s.find('{')
    end = s.rfind('}')
    if start != -1 and end != -1 and end > start:
        candidate = s[start:end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            try:
                return json.loads(clean_comments_and_trailing(candidate))
            except json.JSONDecodeError:
                pass

    return None


class LLMGateway:
    """
    DeepSeek-only LLM gateway (OpenAI-compatible API at api.deepseek.com).

    Agents ask for a tier instead of a vendor model id:
      - "fast" -> settings.DEEPSEEK_FAST_MODEL (default "deepseek-flash", DeepSeek-V4.1-Flash)
      - "pro"  -> settings.DEEPSEEK_PRO_MODEL  (default "deepseek-v4-pro", DeepSeek-V4-Pro)
    With no DEEPSEEK_API_KEY configured, complete_json returns None and every
    agent falls back to its deterministic implementation.
    """

    def __init__(self):
        self.client: Optional[OpenAI] = None
        self._lock = threading.Lock()
        self._last_call_time: float = 0.0
        self._init_client()

    def _init_client(self):
        self.client = None
        if not settings.DEEPSEEK_API_KEY:
            logger.warning("DEEPSEEK_API_KEY not set. LLM agents will run in deterministic mode.")
            return
        try:
            self.client = OpenAI(
                base_url=settings.DEEPSEEK_BASE_URL,
                api_key=settings.DEEPSEEK_API_KEY,
                timeout=DEFAULT_TIMEOUT,
                max_retries=0,
            )
            logger.info(
                f"Configured DeepSeek provider (fast={settings.DEEPSEEK_FAST_MODEL}, "
                f"pro={settings.DEEPSEEK_PRO_MODEL})"
            )
        except Exception as e:
            logger.warning(f"Failed to configure DeepSeek: {e}")
            self.client = None

    @property
    def enabled(self) -> bool:
        return self.client is not None

    @staticmethod
    def resolve_model(model: Optional[str]) -> str:
        """Maps a tier name (or a legacy model label such as
        "DeepSeek-V4-Pro-0813") to the configured DeepSeek model id."""
        if not model:
            return settings.DEEPSEEK_FAST_MODEL
        m = model.strip().lower()
        if m in ("pro", "reasoning") or "pro" in m:
            return settings.DEEPSEEK_PRO_MODEL
        if m in ("fast", "flash") or "flash" in m:
            return settings.DEEPSEEK_FAST_MODEL
        # Already a concrete DeepSeek model id (e.g. "deepseek-flash").
        return model

    def _call(self, kwargs: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        response = self.client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        raw = choice.message.content
        parsed = _extract_json(raw)
        if parsed is None:
            logger.warning(
                f"[deepseek:{kwargs['model']}] Output did not yield valid JSON. "
                f"Finish: {choice.finish_reason}. Raw len: {len(raw or '')}. "
                f"Preview: {repr(raw[:300] if raw else None)}"
            )
        return parsed

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        model: Optional[str] = None,
        max_tokens: int = 4000,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Optional[Dict[str, Any]]:
        """
        Structured JSON completion against DeepSeek. Returns the parsed object,
        or None (caller then uses its deterministic fallback). Transient
        failures (rate limit, connection, timeout, unparseable output) are
        retried once.
        """
        if self.client is None:
            return None

        # Brief inter-call pacing
        with self._lock:
            elapsed = time.time() - self._last_call_time
            if elapsed < 0.2:
                time.sleep(0.2 - elapsed)
            self._last_call_time = time.time()

        active_model = self.resolve_model(model)
        kwargs: Dict[str, Any] = {
            "model": active_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "timeout": timeout,
            "max_tokens": max_tokens,
            # JSON mode: the prompts already instruct the model to emit JSON,
            # which DeepSeek requires alongside this flag.
            "response_format": {"type": "json_object"},
        }
        # DeepSeek V4 models think by default, and reasoning tokens count
        # against max_tokens; for structured extraction we turn it off unless
        # explicitly enabled.
        if not settings.DEEPSEEK_THINKING:
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}

        for attempt in (1, 2):
            try:
                logger.info(f"Invoking [deepseek] model [{active_model}] (max_tokens={max_tokens}, attempt {attempt})...")
                parsed = self._call(kwargs)
                if parsed is not None:
                    return parsed
            except RateLimitError as e:
                logger.warning(f"[deepseek:{active_model}] Rate limited: {e}")
                if attempt == 1:
                    time.sleep(3.0)
            except (APIConnectionError, APITimeoutError) as e:
                logger.warning(f"[deepseek:{active_model}] Connection/timeout error: {e}")
                if attempt == 1:
                    time.sleep(1.0)
            except Exception as e:
                # Auth errors, invalid model id, bad request: retrying won't help.
                logger.warning(f"[deepseek:{active_model}] Invocation error: {e}")
                break

        logger.warning("LLM completion returned None. Calling agent fallback.")
        return None


llm_gateway = LLMGateway()

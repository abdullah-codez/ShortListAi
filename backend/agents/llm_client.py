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

MODEL_ALIASES = {
    "deepseek-v4.1-flash-1017": "deepseek/deepseek-v4.1-flash-1017",
    "deepseek-v4.1-flash": "deepseek/deepseek-v4.1-flash-1017",
    "deepseek-v4-pro-0813": "deepseek/deepseek-v4-pro-0813",
    "deepseek-v4-pro": "deepseek/deepseek-v4-pro-0813",
    "deepseek/deepseek-v4.1-flash-1017": "deepseek/deepseek-v4.1-flash-1017",
    "deepseek/deepseek-v4-pro-0813": "deepseek/deepseek-v4-pro-0813",
}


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


class ProviderConfig:
    def __init__(self, name: str, client: OpenAI, default_model: str):
        self.name = name
        self.client = client
        self.default_model = default_model
        self.cooldown_until: float = 0.0


class LLMGateway:
    """
    LLM Gateway supporting exact model routing for DeepSeek models
    via OpenRouter and direct DeepSeek endpoints.
    """

    def __init__(self):
        self.providers: list[ProviderConfig] = []
        self._lock = threading.Lock()
        self._last_call_time: float = 0.0
        self._init_providers()

    def _init_providers(self):
        self.providers = []

        # 1. OpenRouter (Primary host for DeepSeek-V4.1-Flash-1017 and DeepSeek-V4-Pro-0813)
        if settings.OPENROUTER_API_KEY:
            try:
                or_client = OpenAI(
                    base_url="https://openrouter.ai/api/v1",
                    api_key=settings.OPENROUTER_API_KEY,
                    timeout=DEFAULT_TIMEOUT,
                    max_retries=0,
                )
                self.providers.append(ProviderConfig("openrouter", or_client, "deepseek/deepseek-v4.1-flash-1017"))
                logger.info("Configured OpenRouter provider for DeepSeek models")
            except Exception as e:
                logger.warning(f"Failed to configure OpenRouter: {e}")

        # 2. DeepSeek Direct API (if configured)
        if settings.DEEPSEEK_API_KEY:
            try:
                ds_client = OpenAI(
                    base_url="https://api.deepseek.com/v1",
                    api_key=settings.DEEPSEEK_API_KEY,
                    timeout=DEFAULT_TIMEOUT,
                    max_retries=0,
                )
                self.providers.append(ProviderConfig("deepseek-direct", ds_client, "deepseek-chat"))
                logger.info("Configured direct DeepSeek provider")
            except Exception as e:
                logger.warning(f"Failed to configure DeepSeek direct: {e}")

        # 3. Groq (for general fallback)
        if settings.GROQ_API_KEY:
            try:
                groq_client = OpenAI(
                    base_url="https://api.groq.com/openai/v1",
                    api_key=settings.GROQ_API_KEY,
                    timeout=30.0,
                    max_retries=0,
                )
                self.providers.append(ProviderConfig("groq", groq_client, "openai/gpt-oss-120b"))
                logger.info("Configured Groq provider")
            except Exception as e:
                logger.warning(f"Failed to configure Groq: {e}")

        # 4. OpenAI (if configured)
        if settings.OPENAI_API_KEY:
            try:
                oa_client = OpenAI(
                    api_key=settings.OPENAI_API_KEY,
                    timeout=DEFAULT_TIMEOUT,
                    max_retries=0,
                )
                self.providers.append(ProviderConfig("openai", oa_client, "gpt-4o-mini"))
                logger.info("Configured OpenAI provider")
            except Exception as e:
                logger.warning(f"Failed to configure OpenAI: {e}")

        if not self.providers:
            logger.warning("No LLM API keys configured. LLM agents will run in deterministic mode.")

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        model: Optional[str] = None,
        max_tokens: int = 4000,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Optional[Dict[str, Any]]:
        """
        Executes a structured JSON completion targeting the exact model requested.
        Enforces:
        - Exact model routing for DeepSeek models
        - Explicit max_tokens capping to prevent OpenRouter credit-reservation failures
        - JSON format enforcement
        - Single retry on brief rate-limits
        """
        if not self.providers:
            self._init_providers()

        if not self.providers:
            return None

        # Enforce brief inter-call pacing
        with self._lock:
            elapsed = time.time() - self._last_call_time
            if elapsed < 0.2:
                time.sleep(0.2 - elapsed)
            self._last_call_time = time.time()

        # Resolve model name
        target_model = None
        if model:
            target_model = MODEL_ALIASES.get(model.lower(), model)

        # Find appropriate provider for target model
        candidate_providers = []
        if target_model and ("deepseek" in target_model.lower() or "/" in target_model):
            # Target is a specific OpenRouter model
            candidate_providers = [p for p in self.providers if p.name == "openrouter"]
            if not candidate_providers and settings.DEEPSEEK_API_KEY:
                candidate_providers = [p for p in self.providers if p.name == "deepseek-direct"]
        else:
            candidate_providers = self.providers

        if not candidate_providers:
            candidate_providers = self.providers

        now = time.time()
        for prov in candidate_providers:
            if now < prov.cooldown_until:
                continue

            active_model = target_model or prov.default_model

            # Allocate token budget respecting OpenRouter in-flight credit limits
            safe_tokens = min(max_tokens, 2800) if "pro" in active_model.lower() else min(max_tokens, 3500)

            kwargs: Dict[str, Any] = {
                "model": active_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.2,
                "timeout": timeout,
                "max_tokens": safe_tokens,
                "response_format": {"type": "json_object"}
            }

            if prov.name == "openrouter":
                # For high throughput structured extraction and strategy JSON, disable internal reasoning tokens
                # so the entire context window is dedicated to the comprehensive structured output without token starvation.
                kwargs["extra_body"] = {"reasoning": {"effort": "none"}}

            try:
                logger.info(f"Invoking [{prov.name}] with model [{active_model}] (max_tokens={safe_tokens})...")
                response = prov.client.chat.completions.create(**kwargs)
                raw = response.choices[0].message.content
                parsed = _extract_json(raw)
                if parsed is not None:
                    return parsed
                logger.warning(
                    f"[{prov.name}:{active_model}] Output did not yield valid JSON. "
                    f"Finish: {response.choices[0].finish_reason}. "
                    f"Raw len: {len(raw or '')}. Preview: {repr(raw[:300] if raw else None)}"
                )
            except RateLimitError as e:
                err_str = str(e)
                m = re.search(r'try again in (\d+(?:\.\d+)?)s', err_str)
                if m:
                    wait_sec = float(m.group(1))
                    if wait_sec <= 8.0:
                        sleep_dur = wait_sec + 1.0
                        logger.info(f"Rate limit pause: waiting {sleep_dur:.1f}s...")
                        time.sleep(sleep_dur)
                        try:
                            response = prov.client.chat.completions.create(**kwargs)
                            raw = response.choices[0].message.content
                            parsed = _extract_json(raw)
                            if parsed is not None:
                                return parsed
                        except Exception as retry_err:
                            logger.warning(f"Retry after wait failed: {retry_err}")
                logger.warning(f"[{prov.name}:{active_model}] Rate limit: {e}")
            except Exception as e:
                err_str = str(e)
                m_afford = re.search(r'can only afford (\d+)', err_str)
                if m_afford:
                    affordable = int(int(m_afford.group(1)) * 0.9)
                    logger.info(f"Credit reservation adjustment: retrying with max_tokens={affordable}...")
                    kwargs["max_tokens"] = affordable
                    try:
                        response = prov.client.chat.completions.create(**kwargs)
                        raw = response.choices[0].message.content
                        parsed = _extract_json(raw)
                        if parsed is not None:
                            return parsed
                    except Exception as retry_err:
                        logger.warning(f"Credit retry failed: {retry_err}")
                logger.warning(f"[{prov.name}:{active_model}] Invocation error: {e}")

        logger.warning("LLM completion returned None. Calling agent fallback.")
        return None


llm_gateway = LLMGateway()

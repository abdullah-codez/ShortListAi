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
DEFAULT_TIMEOUT = 12.0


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

    # Find outermost { ... } block
    start = s.find('{')
    end = s.rfind('}')
    if start != -1 and end != -1 and end > start:
        candidate = s[start:end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            cleaned = re.sub(r',\s*([\}\]])', r'\1', candidate)
            try:
                return json.loads(cleaned)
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
    Resilient Multi-Provider LLM Gateway with Automatic Instant Failover.
    Supported upstream providers in priority order:
    1. OpenRouter (nvidia/nemotron-3.5-lightning:free, nvidia/nemotron-3-ultra-550b-a55b:free)
    2. Groq (qwen/qwen3.8-27b, openai/gpt-oss-120b, openai/gpt-oss-20b with auto-wait & retry)
    3. DeepSeek / OpenAI (If configured)
    4. Deterministic engine fallback (if all remote providers are unavailable)
    """

    def __init__(self):
        self.providers: list[ProviderConfig] = []
        self._lock = threading.Lock()
        self._last_call_time: float = 0.0
        self._init_providers()

    def _init_providers(self):
        self.providers = []

        # 1. Groq (High throughput, sub-second inference)
        if settings.GROQ_API_KEY:
            try:
                groq_client = OpenAI(
                    base_url="https://api.groq.com/openai/v1",
                    api_key=settings.GROQ_API_KEY,
                    timeout=10.0,
                    max_retries=0,
                )
                self.providers.append(ProviderConfig("groq-qwen", groq_client, "qwen/qwen3.8-27b"))
                self.providers.append(ProviderConfig("groq-120b", groq_client, "openai/gpt-oss-120b"))
                self.providers.append(ProviderConfig("groq-20b", groq_client, "openai/gpt-oss-20b"))
                logger.info("Configured Groq providers (qwen/qwen3.8-27b, openai/gpt-oss-120b, openai/gpt-oss-20b)")
            except Exception as e:
                logger.warning(f"Failed to configure Groq: {e}")

        # 2. OpenRouter (Secondary fallback with fast timeout)
        if settings.OPENROUTER_API_KEY:
            try:
                or_client = OpenAI(
                    base_url="https://openrouter.ai/api/v1",
                    api_key=settings.OPENROUTER_API_KEY,
                    timeout=DEFAULT_TIMEOUT,
                    max_retries=0,
                )
                primary_model = settings.OPENROUTER_MODEL or "nvidia/nemotron-3.5-lightning:free"
                self.providers.append(ProviderConfig("openrouter-primary", or_client, primary_model))
                logger.info(f"Configured OpenRouter provider (primary: {primary_model})")
            except Exception as e:
                logger.warning(f"Failed to configure OpenRouter: {e}")

        # 3. DeepSeek
        if settings.DEEPSEEK_API_KEY:
            try:
                ds_client = OpenAI(
                    base_url="https://api.deepseek.com/v1",
                    api_key=settings.DEEPSEEK_API_KEY,
                    timeout=DEFAULT_TIMEOUT,
                    max_retries=0,
                )
                self.providers.append(ProviderConfig("deepseek", ds_client, "deepseek-chat"))
                logger.info("Configured DeepSeek provider")
            except Exception as e:
                logger.warning(f"Failed to configure DeepSeek: {e}")

        # 4. OpenAI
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
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Optional[Dict[str, Any]]:
        """
        Executes a structured JSON completion across configured providers with instant failover.
        Includes request rate pacing and short-duration auto-wait retry on rate limits.
        Returns parsed dictionary or None if all providers fail or are rate-limited.
        """
        if not self.providers:
            self._init_providers()

        if not self.providers:
            return None

        # Enforce brief inter-call pacing to prevent burst rate-limits
        with self._lock:
            elapsed = time.time() - self._last_call_time
            if elapsed < 0.3:
                time.sleep(0.3 - elapsed)
            self._last_call_time = time.time()

        now = time.time()
        for prov in self.providers:
            if now < prov.cooldown_until:
                continue

            target_model = model if (model and "openrouter" in prov.name) else prov.default_model

            kwargs: Dict[str, Any] = {
                "model": target_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.2,
                "timeout": timeout,
            }
            if "gpt" in target_model.lower():
                kwargs["response_format"] = {"type": "json_object"}
            if prov.name.startswith("groq"):
                # Groq on_demand tier has strict 1,000 OTPM ceiling; capping max_tokens prevents admission rejection
                kwargs["max_tokens"] = 900

            try:
                response = prov.client.chat.completions.create(**kwargs)
                raw = response.choices[0].message.content
                parsed = _extract_json(raw)
                if parsed is not None:
                    return parsed
                logger.warning(f"[{prov.name}:{target_model}] Output did not yield valid JSON. Attempting next provider...")
            except RateLimitError as e:
                err_str = str(e)
                # OpenRouter daily exhaustion
                if "free-models-per-day" in err_str:
                    prov.cooldown_until = time.time() + 3600.0
                    logger.warning(f"[{prov.name}:{target_model}] OpenRouter free daily limit reached. Failing over to next provider.")
                    continue

                # Check if provider specified a brief retry wait time (e.g. Groq 2-5s window)
                m = re.search(r'try again in (\d+(?:\.\d+)?)s', err_str)
                if m:
                    wait_sec = float(m.group(1))
                    if wait_sec <= 6.0:
                        sleep_duration = wait_sec + 0.5
                        logger.info(f"[{prov.name}:{target_model}] Rate limit pause: waiting {sleep_duration:.1f}s for quota window reset...")
                        time.sleep(sleep_duration)
                        try:
                            response = prov.client.chat.completions.create(**kwargs)
                            raw = response.choices[0].message.content
                            parsed = _extract_json(raw)
                            if parsed is not None:
                                return parsed
                        except Exception as retry_err:
                            logger.warning(f"[{prov.name}:{target_model}] Retry after wait failed: {retry_err}. Failing over.")
                            prov.cooldown_until = time.time() + 60.0
                            continue

                prov.cooldown_until = time.time() + 60.0
                logger.warning(f"[{prov.name}:{target_model}] Rate limit reached (429). Failing over to next provider. Details: {e}")
            except (APITimeoutError, APIConnectionError) as e:
                prov.cooldown_until = time.time() + 45.0
                logger.warning(f"[{prov.name}:{target_model}] Connection/timeout error. Failing over. Details: {e}")
            except Exception as e:
                prov.cooldown_until = time.time() + 30.0
                logger.warning(f"[{prov.name}:{target_model}] Request error: {e}. Failing over to next provider.")

        logger.info("All LLM providers unavailable or exhausted. Using fast deterministic engine.")
        return None


llm_gateway = LLMGateway()

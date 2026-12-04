"""Typed model errors (docs/LLM.md). `code` is the short value stored in `llm_calls`."""


class LLMError(Exception):
    code = "llm_error"


class ModelUnavailable(LLMError):
    """Transport or provider failure after retries (timeouts, 429, 5xx, a refused key)."""

    code = "model_unavailable"


class InvalidOutput(LLMError):
    """The model's reply didn't match the schema, even after one repair attempt."""

    code = "invalid_output"


class BudgetExceeded(LLMError):
    """The run would exceed its call, output-token or cost limit."""

    code = "budget_exceeded"

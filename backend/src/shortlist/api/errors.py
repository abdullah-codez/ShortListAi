"""The API error envelope (docs/API.md → Errors). Exported to the web client by `make types`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

ErrorCode = Literal[
    "invalid_input",
    "latex_parse_error",
    "invalid_op",
    "unauthenticated",
    "not_found",
    "version_conflict",
    "file_too_large",
    "text_too_long",
    "unsupported_file_type",
    "replica_unsupported",
    "not_ready",
    "quota_exceeded",
    "rate_limited",
    "internal",
    "model_unavailable",
    "budget_exceeded",
    "compile_failed",
]


class ErrorBody(BaseModel):
    # The server always sends `detail`, so the exported schema marks it required.
    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )

    code: ErrorCode = Field(title="ErrorCode")
    message: str  # plain-language message for the user
    detail: dict[str, JsonValue] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    error: ErrorBody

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


class ApiError(Exception):
    """An error the API returns as the envelope above, with its HTTP status (API.md → Errors)."""

    def __init__(
        self, status: int, code: ErrorCode, message: str, detail: dict[str, JsonValue] | None = None
    ) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.detail = detail or {}

    def envelope(self) -> dict[str, JsonValue]:
        body = ErrorEnvelope(
            error=ErrorBody(code=self.code, message=self.message, detail=self.detail)
        )
        return body.model_dump(mode="json")

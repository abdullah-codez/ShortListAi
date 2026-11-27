"""api/errors.py matches the error table in docs/API.md (contract first)."""

import re
from typing import get_args

import pytest
from pydantic import ValidationError

from shortlist.api.errors import ErrorBody, ErrorCode, ErrorEnvelope
from tests.paths import REPO_ROOT


def _codes_in_api_doc() -> set[str]:
    text = (REPO_ROOT / "docs" / "API.md").read_text(encoding="utf-8")
    table = text.split("## Errors", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in table.splitlines() if re.match(r"^\| (\d{3}|5xx) ", line)]
    return {code for row in rows for code in re.findall(r"`([a-z_]+)`", row.split("|")[2])}


def test_error_codes_match_api_md() -> None:
    assert set(get_args(ErrorCode)) == _codes_in_api_doc()


def test_envelope_shape() -> None:
    body = ErrorEnvelope(error=ErrorBody(code="quota_exceeded", message="Come back tomorrow"))
    assert body.model_dump() == {
        "error": {"code": "quota_exceeded", "message": "Come back tomorrow", "detail": {}}
    }


def test_unknown_codes_and_extra_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ErrorBody.model_validate({"code": "made_up", "message": "x"})
    with pytest.raises(ValidationError):
        ErrorBody.model_validate({"code": "internal", "message": "x", "trace": "..."})
    with pytest.raises(ValidationError):
        ErrorBody.model_validate({"code": "internal", "message": "x", "detail": [1]})
    with pytest.raises(ValidationError):
        ErrorEnvelope.model_validate({"error": {"code": "internal", "message": "x"}, "extra": 1})

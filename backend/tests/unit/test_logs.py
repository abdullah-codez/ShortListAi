"""Standard-library logs go out as JSON with the WebSocket token redacted (M1-T10)."""

import json
import logging

import pytest

from shortlist.logs import configure_logging, redact


def test_redact_hides_token_values_only() -> None:
    assert redact("GET /v1/ws?token=abc.def.ghi&x=1") == "GET /v1/ws?token=[redacted]&x=1"


def test_uvicorn_access_logs_are_json_without_the_token(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1", "GET", "/v1/ws?token=secret.jwt.value", "1.1", 101
    )
    line = capsys.readouterr().err.strip().splitlines()[-1]
    record = json.loads(line)
    assert record["logger"] == "uvicorn.access"
    assert "secret.jwt.value" not in line
    assert "token=[redacted]" in record["event"]

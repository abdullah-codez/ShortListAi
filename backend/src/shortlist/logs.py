"""Structured JSON logging (.claude/rules/python-backend.md).

Log ids, counts and timings only. Never resume text, JD text, prompts or model outputs.
Standard-library loggers (uvicorn, psycopg, httpx) go through the same JSON renderer, and any
`token=` query value (the WebSocket's JWT, API.md) is redacted before it is written.
"""

import logging
import re
import sys
from typing import Any

import structlog

_TOKEN = re.compile(r"(token=)[^&\s\"']+")
REDACTED = r"\1[redacted]"
_STDLIB_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "psycopg", "httpx")


def redact(text: str) -> str:
    return _TOKEN.sub(REDACTED, text)


def _redact_event(_: Any, __: str, event: Any) -> Any:
    for key, value in event.items():
        if isinstance(value, str) and "token=" in value:
            event[key] = redact(value)
        elif isinstance(value, tuple):  # stdlib %-style args (uvicorn's access log)
            event[key] = tuple(redact(v) if isinstance(v, str) else v for v in value)
    return event


def configure_logging(level: int = logging.INFO) -> None:
    shared: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    structlog.configure(
        processors=[
            *shared,
            structlog.processors.dict_tracebacks,
            _redact_event,
            structlog.processors.JSONRenderer(sort_keys=True),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=[*shared, structlog.stdlib.add_logger_name],
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                _redact_event,
                structlog.processors.JSONRenderer(sort_keys=True),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in _STDLIB_LOGGERS:  # uvicorn installs its own handlers; send them to ours
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True


def get_logger(name: str) -> structlog.typing.FilteringBoundLogger:
    logger: structlog.typing.FilteringBoundLogger = structlog.get_logger(name)
    return logger

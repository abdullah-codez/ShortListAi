"""FastAPI application (docs/API.md); base path `/v1`.

Patterns re-implemented from v1 `main.py` (MIGRATION_FROM_V1.md): CORS from an explicit
allow-list (S3), upload validation before anything is stored or charged (S4: `BodyLimit` here,
then `api/services.py`), background tasks kept until they finish (S7, `spawn`), and WebSocket
sends that can't fail silently (S8, `routes/ws.py`). Every error leaves as the API.md envelope.
"""

import asyncio
import json
from collections.abc import Coroutine
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from shortlist.api.errors import ApiError
from shortlist.api.routes import documents, misc, profile, resumes, tailor, ws
from shortlist.config import Settings, get_settings
from shortlist.logs import configure_logging, get_logger

API_VERSION = "2.0.0.dev0"
FORM_OVERHEAD = 64 * 1024  # multipart boundaries and headers around the file
log = get_logger(__name__)


def spawn(app: FastAPI, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
    """Start a background task and keep a reference until it ends (v1 bug S7: a bare
    create_task can be garbage-collected mid-run). Routes that start work use this."""
    tasks: set[asyncio.Task[Any]] = app.state.tasks
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return task


class _TooLarge(StarletteHTTPException):
    """An HTTPException so FastAPI's body parsing re-raises it (any other error there would
    become a 400); `http_error` maps it to 413 `file_too_large`."""

    def __init__(self) -> None:
        super().__init__(413, "the request is too large")


class BodyLimit:
    """Refuse a request body over `limit` bytes before anything parses or stores it (SECURITY.md:
    never buffer an unbounded body). Checks Content-Length, then counts what actually arrives."""

    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        declared = headers.get(b"content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > self.limit):
            await self._refuse(send)
            return
        seen = 0
        started = False

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.limit:
                    raise _TooLarge
            return message

        async def tracked(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted, tracked)
        except _TooLarge:
            if not started:
                await self._refuse(send)

    async def _refuse(self, send: Send) -> None:
        error = ApiError(413, "file_too_large", "the request is too large")
        body = json.dumps(error.envelope()).encode()
        headers = [(b"content-type", b"application/json"),
                   (b"content-length", str(len(body)).encode())]  # fmt: skip
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": body})


_HTTP_CODES = {401: "unauthenticated", 404: "not_found", 413: "file_too_large", 429: "rate_limited"}


def _http_error(exc: StarletteHTTPException) -> ApiError:
    if exc.status_code in _HTTP_CODES:
        return ApiError(exc.status_code, _HTTP_CODES[exc.status_code], str(exc.detail))  # type: ignore[arg-type]
    if exc.status_code >= 500:
        return ApiError(500, "internal", "something went wrong on our side; try again")
    return ApiError(400, "invalid_input", str(exc.detail))  # 405 and other client errors


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()
    app = FastAPI(title="ShortListAI API", version=API_VERSION)
    app.state.settings = settings
    app.state.tasks = set()
    app.add_middleware(BodyLimit, limit=int(settings.upload_max_mb * 2**20) + FORM_OVERHEAD)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_list(), allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )  # fmt: skip

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(exc.envelope(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        first = errors[0] if errors else {}
        detail: dict[str, Any] = {
            "field": ".".join(str(p) for p in first.get("loc", ())),
            "msg": first.get("msg", ""),
        }
        error = ApiError(400, "invalid_input", "the request is invalid", detail)
        return JSONResponse(error.envelope(), status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        error = _http_error(exc)
        return JSONResponse(error.envelope(), status_code=error.status)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("api.unhandled", error=type(exc).__name__, path=request.url.path)
        error = ApiError(500, "internal", "something went wrong on our side; try again")
        return JSONResponse(error.envelope(), status_code=500)

    for module in (misc, resumes, documents, tailor, profile, ws):
        app.include_router(module.router)
    return app


app = create_app()

"""FastAPI application (docs/API.md); base path `/v1`.

Patterns re-implemented from v1 `main.py` (MIGRATION_FROM_V1.md): CORS from an explicit
allow-list (S3), upload validation before anything is stored (S4, `api/services.py`),
background tasks kept until they finish (S7, `spawn`), and WebSocket sends that can't fail
silently (S8, `routes/ws.py`). Errors leave as the API.md envelope.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from shortlist.api.errors import ApiError
from shortlist.api.routes import documents, misc, resumes, ws
from shortlist.config import Settings, get_settings
from shortlist.logs import configure_logging

API_VERSION = "2.0.0.dev0"


def spawn(app: FastAPI, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
    """Start a background task and keep a reference until it ends (v1 bug S7: a bare
    create_task can be garbage-collected mid-run)."""
    tasks: set[asyncio.Task[Any]] = app.state.tasks
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return task


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()
    app = FastAPI(title="ShortListAI API", version=API_VERSION)
    app.state.settings = settings
    app.state.tasks = set()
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
            "field": ".".join(str(p) for p in first.get("loc", ())), "msg": first.get("msg", ""),
        }  # fmt: skip
        error = ApiError(400, "invalid_input", "the request is invalid", detail)
        return JSONResponse(error.envelope(), status_code=400)

    for module in (misc, resumes, documents, ws):
        app.include_router(module.router)
    return app


app = create_app()

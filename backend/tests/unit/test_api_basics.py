"""API pieces that need no database (M1-T10): auth, CORS (v1 S3), upload validation (S4),
background task references (S7) and WebSocket safe sends (S8)."""

import asyncio
import gc
import time
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from shortlist.api.app import create_app, spawn
from shortlist.api.auth import user_from_token
from shortlist.api.errors import ApiError
from shortlist.api.routes.ws import safe_send
from shortlist.api.services import check_upload
from shortlist.config import ConfigError, Settings
from tests.minipdf import MiniPage, build

SECRET = "test-secret-that-is-long-enough-for-hs256"


def settings(**kw: Any) -> Settings:
    return Settings(_env_file=None, supabase_jwt_secret=SECRET, **kw)


def token(
    sub: str, *, secret: str = SECRET, exp: float | None = None, aud: str = "authenticated"
) -> str:
    claims = {"sub": sub, "aud": aud, "exp": exp if exp is not None else time.time() + 600}
    return jwt.encode(claims, secret, algorithm="HS256")


# ------------------------------------------------------------------ auth


def test_a_valid_token_gives_its_user() -> None:
    user = uuid4()
    assert user_from_token(token(str(user)), settings()) == user


@pytest.mark.parametrize(
    "bad",
    [
        token(str(uuid4()), secret="another-secret-that-is-long-enough"),  # forged
        token(str(uuid4()), exp=time.time() - 3600),  # expired
        token(str(uuid4()), aud="anon"),  # wrong audience
        token("not-a-uuid"),
        "garbage",
    ],
)
def test_bad_tokens_are_unauthenticated(bad: str) -> None:
    with pytest.raises(ApiError) as exc:
        user_from_token(bad, settings())
    assert (exc.value.status, exc.value.code) == (401, "unauthenticated")


def test_routes_need_a_bearer_token() -> None:
    client = TestClient(create_app(settings()))
    response = client.get("/v1/resumes")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


# ------------------------------------------------------------------ CORS (v1 S3)


def _preflight(client: TestClient, origin: str) -> Any:
    headers = {"Origin": origin, "Access-Control-Request-Method": "GET"}
    return client.options("/v1/health", headers=headers)


def test_cors_allows_only_listed_origins() -> None:
    client = TestClient(create_app(settings(cors_origins="https://app.example")))
    ok = _preflight(client, "https://app.example")
    evil = _preflight(client, "https://evil.example")
    assert ok.headers.get("access-control-allow-origin") == "https://app.example"
    assert "access-control-allow-origin" not in evil.headers


def test_a_wildcard_origin_is_refused() -> None:
    with pytest.raises(ConfigError):
        settings(cors_origins="*").cors_list()


# ------------------------------------------------------------------ uploads (v1 S4)


def _pdf(pages: int = 1) -> bytes:
    return build([MiniPage().text(72, 100, [f"Page {n}"]) for n in range(pages)])


@pytest.mark.parametrize(
    ("data", "status", "code"),
    [
        (b"", 400, "invalid_input"),
        (b"%PDF-" + b"x" * 200, 413, "file_too_large"),
        (b"PK\x03\x04 a zip", 415, "unsupported_file_type"),
        (b"%PDF-1.4 broken", 400, "invalid_input"),
    ],
)
def test_bad_uploads_are_refused(data: bytes, status: int, code: str) -> None:
    limit = 100 if code == "file_too_large" else 10_000
    with pytest.raises(ApiError) as exc:
        check_upload(data, limit_bytes=limit)
    assert (exc.value.status, exc.value.code) == (status, code)


def test_more_than_ten_pages_is_refused() -> None:
    with pytest.raises(ApiError, match="11 pages"):
        check_upload(_pdf(11), limit_bytes=10**7)


def test_a_good_upload_passes_with_its_hash_and_pages() -> None:
    checked = check_upload(_pdf(2), limit_bytes=10**7)
    assert (checked.pages, len(checked.sha256)) == (2, 64)


# ------------------------------------------------------------------ background tasks (v1 S7)


def test_spawned_tasks_are_kept_until_they_finish() -> None:
    app = create_app(settings())
    done: list[int] = []

    async def scenario() -> None:
        async def job() -> None:
            await asyncio.sleep(0.05)
            done.append(1)

        spawn(app, job())
        gc.collect()  # a bare create_task could be collected here
        assert len(app.state.tasks) == 1
        await asyncio.sleep(0.1)

    asyncio.run(scenario())
    assert done == [1]
    assert app.state.tasks == set()


# ------------------------------------------------------------------ WebSocket sends (v1 S8)


class DeadSocket:
    async def send_json(self, message: Any) -> None:
        raise RuntimeError("Cannot call send once a close message has been sent")


class LiveSocket:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def send_json(self, message: Any) -> None:
        self.sent.append(message)


def test_safe_send_reports_a_dead_socket_instead_of_raising() -> None:
    assert asyncio.run(safe_send(DeadSocket(), {"type": "ping"})) is False  # type: ignore[arg-type]
    live = LiveSocket()
    assert asyncio.run(safe_send(live, {"type": "ping"})) is True  # type: ignore[arg-type]
    assert live.sent == [{"type": "ping"}]


def test_a_websocket_without_a_valid_token_is_closed() -> None:
    from starlette.websockets import WebSocketDisconnect

    client = TestClient(create_app(settings()))
    # Accepted, then closed with 4401: a close before accept would reach a browser as 1006.
    with (
        client.websocket_connect("/v1/ws?token=bad") as ws,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        ws.receive_json()
    assert exc.value.code == 4401


# ------------------------------------------------------------------ storage backends


def test_every_process_gets_a_working_storage_backend(tmp_path: Any) -> None:
    """The API, the ingest worker and the compile worker share `make_storage` (M1-T10 review)."""
    from shortlist.compile import worker as compile_worker
    from shortlist.store.storage import LocalStorage, SupabaseStorage, make_storage

    remote = make_storage(settings(storage_backend="supabase", supabase_url="https://x.example",
                                   supabase_service_role_key="k"))  # fmt: skip
    assert isinstance(remote, SupabaseStorage)
    local = make_storage(settings(storage_local_dir=tmp_path))
    assert isinstance(local, LocalStorage)
    assert local.secret != SECRET.encode()  # the dev link key is derived, not the JWT secret
    assert compile_worker.make_storage is make_storage
    with pytest.raises(ConfigError):
        make_storage(settings(storage_backend="supabase"))

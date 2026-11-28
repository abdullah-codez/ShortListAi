"""M1-T10 done-when: upload a Jake's PDF → ingest → base document v0 → compiled PDF; studio ops
and LaTeX edits make new versions; another user's rows read as missing; RLS on direct access."""

import asyncio
import time
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import AsyncConnection

from shortlist import worker
from shortlist.api.app import create_app
from shortlist.compile import worker as compile_worker
from shortlist.config import Settings
from shortlist.store.migrate import apply_pending
from shortlist.store.storage import LocalStorage
from tests.paths import MIGRATIONS_DIR, REPO_ROOT

pytestmark = pytest.mark.integration
SECRET = "integration-secret-that-is-long-enough"
PDF = REPO_ROOT / "corpus" / "replica" / "synthetic" / "synth-jakes-0-0000.pdf"


def _run(coro: Any) -> Any:
    return asyncio.run(coro, loop_factory=asyncio.SelectorEventLoop)


def _token(user: UUID) -> dict[str, str]:
    claims = {"sub": str(user), "aud": "authenticated", "exp": time.time() + 600}
    return {"Authorization": f"Bearer {jwt.encode(claims, SECRET, algorithm='HS256')}"}


@pytest.fixture
def env(fresh_db: str, tmp_path: Path, tectonic_bin: str) -> Any:
    apply_pending(fresh_db, MIGRATIONS_DIR)
    users = (uuid4(), uuid4())
    with psycopg.connect(fresh_db, autocommit=True) as conn:
        for u in users:
            conn.execute("insert into auth.users (id) values (%s)", (u,))
    settings = Settings(
        _env_file=None, database_url=fresh_db, supabase_jwt_secret=SECRET,
        storage_local_dir=tmp_path / "storage", tectonic_bin=tectonic_bin, uploads_per_hour=3,
    )  # fmt: skip
    client = TestClient(
        create_app(settings), backend_options={"loop_factory": asyncio.SelectorEventLoop}
    )
    storage = LocalStorage(settings.storage_local_dir, SECRET.encode())
    return client, settings, storage, users


async def _drain(settings: Settings, storage: LocalStorage) -> None:
    async with await AsyncConnection.connect(settings.database_url or "", autocommit=True) as c:
        while await worker.run_once(c, worker="t", storage=storage):
            pass
        while await compile_worker.run_once(c, worker="t", storage=storage, settings=settings):
            pass


def _upload(client: TestClient, user: UUID, data: bytes, name: str = "r.pdf") -> Any:
    files = {"file": (name, data, "application/pdf")}
    return client.post("/v1/resumes", files=files, headers=_token(user))


def test_upload_ingest_compile_and_edit(env: Any) -> None:
    client, settings, storage, (alice, bob) = env
    assert client.get("/v1/health").json()["db"] is True
    created = _upload(client, alice, PDF.read_bytes())
    assert created.status_code == 201, created.text
    resume_id = created.json()["resume_id"]
    _run(_drain(settings, storage))

    resume = client.get(f"/v1/resumes/{resume_id}", headers=_token(alice)).json()
    assert (resume["status"], resume["tier"], resume["adapter"]) == ("ready", "A", "jakes")
    doc_id = resume["base_document_id"]
    doc = client.get(f"/v1/documents/{doc_id}", headers=_token(alice)).json()
    assert (doc["version"], doc["compile_status"]) == (0, "ok")
    assert doc["pdf_url"]
    assert doc["layout_map"]
    pdf = client.get(doc["pdf_url"])
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")

    # Another user sees nothing of Alice's.
    assert client.get(f"/v1/resumes/{resume_id}", headers=_token(bob)).status_code == 404
    assert client.get(f"/v1/documents/{doc_id}", headers=_token(bob)).status_code == 404
    assert client.get("/v1/resumes", headers=_token(bob)).json() == []

    # LaTeX round trip makes version 1; a stale base version is a conflict.
    tex = client.get(f"/v1/documents/{doc_id}/latex", headers=_token(alice)).json()["tex"]
    put = client.put(f"/v1/documents/{doc_id}/latex", headers=_token(alice),
                     json={"base_version": 0, "tex": tex})  # fmt: skip
    assert put.status_code == 200, put.text
    assert put.json()["version"] == 1
    stale = client.put(f"/v1/documents/{doc_id}/latex", headers=_token(alice),
                       json={"base_version": 0, "tex": tex})  # fmt: skip
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "version_conflict"
    assert stale.json()["error"]["detail"] == {"current_version": 1}
    no_end = tex.replace(r"\end{document}", "")
    body = {"base_version": 1, "tex": no_end}
    broken = client.put(f"/v1/documents/{doc_id}/latex", headers=_token(alice), json=body)
    assert broken.status_code == 400

    _run(_drain(settings, storage))
    v1 = client.get(f"/v1/documents/{doc_id}", headers=_token(alice)).json()
    assert (v1["version"], v1["compile_status"]) == (1, "ok")
    assert v1["tree"] == doc["tree"]


def test_non_pdf_uploads_store_nothing_and_rate_limit_applies(env: Any) -> None:
    client, settings, _, (alice, _bob) = env
    bad = _upload(client, alice, b"PK\x03\x04 not a pdf")
    assert bad.status_code == 415
    assert client.get("/v1/resumes", headers=_token(alice)).json() == []
    assert not (settings.storage_local_dir / "uploads").exists()
    for _ in range(3):
        assert _upload(client, alice, PDF.read_bytes()).status_code == 201
    limited = _upload(client, alice, PDF.read_bytes())
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"


def test_a_non_jakes_pdf_ends_unsupported_with_a_reason(env: Any) -> None:
    from tests.minipdf import MiniPage, build

    client, settings, storage, (alice, _bob) = env
    lines: list[str | float] = [
        f"Line {n} of a plain document that is not a resume template" for n in range(12)
    ]
    data = build([MiniPage().text(72, 100, lines)])
    resume_id = _upload(client, alice, data).json()["resume_id"]
    _run(_drain(settings, storage))
    resume = client.get(f"/v1/resumes/{resume_id}", headers=_token(alice)).json()
    assert resume["status"] == "unsupported"
    assert resume["error"]["code"] == "replica_unsupported"
    assert resume["error"]["message"]
    assert resume["base_document_id"] is None


def test_rls_limits_direct_access_to_the_owner(env: Any) -> None:
    client, settings, storage, (alice, bob) = env
    _upload(client, alice, PDF.read_bytes())
    _run(_drain(settings, storage))
    with psycopg.connect(settings.database_url or "") as conn:
        for user, expected in ((alice, 1), (bob, 0)):
            with conn.transaction():
                conn.execute("set local role authenticated")
                conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(user),))
                counts = [
                    conn.execute(f"select count(*) from {t}").fetchone()[0]  # type: ignore[index]
                    for t in ("resumes", "documents", "document_versions")
                ]
            assert counts == [expected, expected, expected], (user, counts)


def test_websocket_replays_ingest_and_compile_events(env: Any) -> None:
    client, settings, storage, (alice, bob) = env
    resume_id = _upload(client, alice, PDF.read_bytes()).json()["resume_id"]
    _run(_drain(settings, storage))
    doc_id = client.get(f"/v1/resumes/{resume_id}", headers=_token(alice)).json()[
        "base_document_id"
    ]
    token = _token(alice)["Authorization"].removeprefix("Bearer ")
    with client.websocket_connect(f"/v1/ws?token={token}") as ws:
        ws.send_json({"type": "subscribe", "run_id": resume_id, "after_seq": 0})
        done = ws.receive_json()
        assert (done["type"], done["run_id"], done["document_id"]) == ("done", resume_id, doc_id)
        ws.send_json({"type": "subscribe", "document_id": doc_id})
        compiled = ws.receive_json()
        assert compiled["type"] == "compiled"
        assert compiled["seq"] > done["seq"]
        assert compiled["pdf_url"].startswith("/v1/dev/files/outputs/")
        assert compiled["layout_map"]

    async def bobs_view() -> list[Any]:
        from shortlist.api.routes.ws import _events

        async with await AsyncConnection.connect(settings.database_url or "") as c:
            return await _events(c, bob, {UUID(doc_id)}, {UUID(resume_id)}, 0, storage)

    assert _run(bobs_view()) == []  # Bob subscribing to Alice's ids gets nothing


def test_studio_edits_are_rate_limited(env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from shortlist.api.routes import documents as routes

    client, settings, storage, (alice, _bob) = env
    monkeypatch.setattr(routes, "STUDIO_PER_MINUTE", 1)
    resume_id = _upload(client, alice, PDF.read_bytes()).json()["resume_id"]
    _run(_drain(settings, storage))
    doc_id = client.get(f"/v1/resumes/{resume_id}", headers=_token(alice)).json()[
        "base_document_id"
    ]
    tex = client.get(f"/v1/documents/{doc_id}/latex", headers=_token(alice)).json()["tex"]
    url = f"/v1/documents/{doc_id}/latex"
    first = client.put(url, headers=_token(alice), json={"base_version": 0, "tex": tex})
    assert first.status_code == 200
    second = client.put(url, headers=_token(alice), json={"base_version": 1, "tex": tex})
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "rate_limited"

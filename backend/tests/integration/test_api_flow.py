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
        while await worker.run_once(c, worker="t", storage=storage, settings=settings):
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
    # "Looks right" on a resume that is already ready is fine (a Jake's resume has no review data)
    assert client.get(f"/v1/resumes/{resume_id}/review", headers=_token(alice)).json()["can_accept"]
    assert client.post(f"/v1/resumes/{resume_id}/accept", headers=_token(alice)).json() == {
        "status": "ready"
    }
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


def test_a_page_of_plain_text_goes_to_review_with_its_lines_listed(env: Any) -> None:
    """A PDF no template matches is read by the generic path; text it can't place is listed, and
    nothing can be accepted from it (REVISED.md §1: no silent loss)."""
    from tests.minipdf import MiniPage, build

    client, settings, storage, (alice, _bob) = env
    page = MiniPage()
    for n in range(12):
        page.text(72, 100 + 14 * n, [f"Line {n} of a plain document that is not a resume template"])
    resume_id = _upload(client, alice, build([page])).json()["resume_id"]
    _run(_drain(settings, storage))
    headers = _token(alice)
    resume = client.get(f"/v1/resumes/{resume_id}", headers=headers).json()
    assert resume["status"] == "needs_review"
    assert resume["base_document_id"] is None
    review = client.get(f"/v1/resumes/{resume_id}/review", headers=headers).json()
    assert review["missing_lines"]
    assert not review["can_accept"]
    assert client.post(f"/v1/resumes/{resume_id}/accept", headers=headers).status_code == 409
    picked = client.post(
        f"/v1/resumes/{resume_id}/template", headers=headers,
        json={"adapter": "generic", "preset": "classic_serif"},
    )  # fmt: skip
    assert picked.status_code == 409  # there is no content to put in a template


def test_a_generic_resume_is_replicated_reviewed_accepted_and_restyled(env: Any) -> None:
    import json

    from shortlist.adapters.generic.presets import preset_style
    from tests.integration.test_ingest_tier_b import render_generic

    client, settings, storage, (alice, bob) = env
    tree = json.loads(
        (REPO_ROOT / "corpus" / "replica" / "synthetic" / "synth-jakes-0-0004.tree.json").read_text(
            encoding="utf-8"
        )
    )
    data = render_generic(tree, preset_style("modern_sans"), settings.tectonic_bin)
    resume_id = _upload(client, alice, data).json()["resume_id"]
    _run(_drain(settings, storage))
    headers = _token(alice)
    resume = client.get(f"/v1/resumes/{resume_id}", headers=headers).json()
    assert resume["tier"] == "B"
    assert resume["status"] == "ready"
    assert resume["adapter"] == "generic"
    document_id = resume["base_document_id"]
    assert document_id
    review = client.get(f"/v1/resumes/{resume_id}/review", headers=headers).json()
    assert review["original_pages"]
    assert review["replica_ready"]
    assert review["replica_pages"]
    assert review["can_accept"]
    assert review["missing_lines"] == []
    assert client.post(f"/v1/resumes/{resume_id}/accept", headers=headers).json() == {
        "status": "ready"
    }
    bad = client.post(
        f"/v1/resumes/{resume_id}/template",
        headers=headers,
        json={"adapter": "generic", "preset": "nope"},
    )
    assert bad.status_code == 400
    picked = client.post(
        f"/v1/resumes/{resume_id}/template",
        headers=headers,
        json={"adapter": "generic", "preset": "classic_serif"},
    )
    assert picked.json() == {"status": "ready", "base_document_id": document_id}
    doc = client.get(f"/v1/documents/{document_id}", headers=headers).json()
    assert doc["version"] == 1
    assert doc["created_by"] == "studio"
    assert doc["style"]["fonts"]["body"]["family"] == "latin-modern-roman"
    # another user sees none of it
    assert client.get(f"/v1/resumes/{resume_id}/review", headers=_token(bob)).status_code == 404
    assert client.post(f"/v1/resumes/{resume_id}/accept", headers=_token(bob)).status_code == 404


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
        from shortlist.api.routes.ws import Subscription, _events

        async with await AsyncConnection.connect(settings.database_url or "") as c:
            subs = [Subscription("document_id", UUID(doc_id), 0),
                    Subscription("run_id", UUID(resume_id), 0)]  # fmt: skip
            return [e for sub in subs for e in await _events(c, bob, sub, storage)]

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


def _ready_document(env: Any) -> tuple[str, dict[str, Any]]:
    client, settings, storage, (alice, _bob) = env
    resume_id = _upload(client, alice, PDF.read_bytes()).json()["resume_id"]
    _run(_drain(settings, storage))
    doc_id = client.get(f"/v1/resumes/{resume_id}", headers=_token(alice)).json()[
        "base_document_id"
    ]
    return doc_id, client.get(f"/v1/documents/{doc_id}", headers=_token(alice)).json()


def _first_bullet(node: dict[str, Any]) -> str | None:
    if node["kind"] == "bullet":
        return str(node["id"])
    for child in node.get("children", []):
        if (found := _first_bullet(child)) is not None:
            return found
    return None


def _hide(base: int, node_id: str) -> dict[str, Any]:
    return {"base_version": base, "ops": [{"op": "hide", "node_id": node_id}]}


def test_patch_applies_ops_and_rejects_bad_ones(env: Any) -> None:
    client, _settings, _storage, (alice, bob) = env
    doc_id, doc = _ready_document(env)
    bullet = _first_bullet(doc["tree"]["root"])
    assert bullet is not None
    url = f"/v1/documents/{doc_id}"
    ok = client.patch(url, headers=_token(alice), json=_hide(0, bullet))
    assert ok.json() == {"version": 1}
    bad = client.patch(url, headers=_token(alice), json=_hide(1, "nope"))
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_op"
    assert bad.json()["error"]["detail"]["index"] == 0
    ahead = client.patch(url, headers=_token(alice), json=_hide(7, bullet))
    assert ahead.status_code == 409
    assert ahead.json()["error"]["detail"] == {"current_version": 1}
    # Bob can neither read nor change Alice's document.
    for method, path, body in (
        ("patch", url, {"base_version": 1, "ops": [{"op": "hide", "node_id": bullet}]}),
        ("get", f"{url}/latex", None),
        ("put", f"{url}/latex", {"base_version": 1, "tex": "x"}),
    ):
        response = client.request(method, path, headers=_token(bob), json=body)
        assert response.status_code == 404, (method, path)
        assert response.json()["error"]["code"] == "not_found"


def test_a_latex_parse_error_reports_line_and_column(env: Any) -> None:
    client, _settings, _storage, (alice, _bob) = env
    doc_id, _doc = _ready_document(env)
    tex = client.get(f"/v1/documents/{doc_id}/latex", headers=_token(alice)).json()["tex"]
    body = {"base_version": 0, "tex": tex.replace(r"\end{document}", "") + "{"}
    response = client.put(f"/v1/documents/{doc_id}/latex", headers=_token(alice), json=body)
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "latex_parse_error"
    assert set(error["detail"]) == {"line", "col"}
    assert error["detail"]["line"] >= 1


def test_an_oversized_body_is_refused_before_parsing(env: Any) -> None:
    client, settings, _storage, (alice, _bob) = env
    big = b"%PDF-1.4\n" + b"0" * (6 * 2**20)
    response = _upload(client, alice, big)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
    assert not (settings.storage_local_dir / "uploads").exists()


def test_unknown_routes_use_the_error_envelope(env: Any) -> None:
    client, *_ = env
    response = client.get("/v1/nothing-here")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_a_dead_ingest_job_fails_the_resume_loudly(env: Any) -> None:
    client, settings, storage, (alice, _bob) = env
    resume_id = _upload(client, alice, PDF.read_bytes()).json()["resume_id"]
    with psycopg.connect(settings.database_url or "", autocommit=True) as conn:
        conn.execute(
            "update jobs set status = 'running', attempts = max_attempts, locked_by = 'dead',"
            " locked_at = now() - interval '1 day' where kind = 'ingest'"
        )
    _run(_drain(settings, storage))
    resume = client.get(f"/v1/resumes/{resume_id}", headers=_token(alice)).json()
    assert resume["status"] == "failed"
    assert resume["error"]["code"] == "internal"


def test_a_late_commit_with_a_lower_seq_is_still_delivered(env: Any) -> None:
    from shortlist.api.routes.ws import Subscription, _events

    _client, settings, storage, (alice, _bob) = env
    run = uuid4()

    async def scenario() -> list[int]:
        async with await AsyncConnection.connect(settings.database_url or "", autocommit=True) as c:
            for seq in (100, 50):  # 50 commits after 100 was sent
                await c.execute(
                    "insert into run_events (seq, user_id, run_id, type, payload)"
                    " values (%s, %s, %s, 'stage', '{}')",
                    (seq, alice, run),
                )
            sub = Subscription("run_id", run, 99)
            sub.sent.add(100)
            return [e["seq"] for e in await _events(c, alice, sub, storage)]

    assert _run(scenario()) == [50]


def test_a_chunked_oversized_body_is_413_too(env: Any) -> None:
    client, _settings, _storage, (alice, _bob) = env

    def chunks() -> Any:
        for _ in range(7):
            yield b"0" * 2**20

    response = client.post("/v1/resumes", content=chunks(), headers={
        **_token(alice), "Content-Type": "multipart/form-data; boundary=x"})  # fmt: skip
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_a_non_json_websocket_frame_gets_an_error_and_the_socket_stays_open(env: Any) -> None:
    client, _settings, _storage, (alice, _bob) = env
    token = _token(alice)["Authorization"].removeprefix("Bearer ")
    with client.websocket_connect(f"/v1/ws?token={token}") as ws:
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_bytes(b"\x00")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "subscribe"})
        assert ws.receive_json()["error"]["code"] == "invalid_input"


def test_revert_lists_and_exports(env: Any) -> None:
    client, _settings, _storage, (alice, bob) = env
    doc_id, doc = _ready_document(env)
    bullet = _first_bullet(doc["tree"]["root"])
    assert bullet is not None
    url = f"/v1/documents/{doc_id}"
    assert client.patch(url, headers=_token(alice), json=_hide(0, bullet)).json() == {"version": 1}
    # undo is a new version that copies version 0
    assert client.post(f"{url}/revert", headers=_token(alice), json={"to_version": 0}).json() == {
        "version": 2
    }
    now = client.get(url, headers=_token(alice)).json()
    assert (now["version"], now["parent_version"]) == (2, 1)
    assert now["tree"] == doc["tree"]
    missing = client.post(f"{url}/revert", headers=_token(alice), json={"to_version": 9})
    assert missing.status_code == 404
    listed = client.get("/v1/documents", headers=_token(alice)).json()
    assert [d["id"] for d in listed] == [doc_id]
    assert client.get("/v1/documents", headers=_token(bob)).json() == []
    tex = client.get(f"{url}/export?format=tex", headers=_token(alice))
    assert tex.status_code == 200
    assert tex.text.startswith("%") or r"\documentclass" in tex.text
    assert "attachment" in tex.headers["content-disposition"]
    assert client.get(f"{url}/export?format=zip", headers=_token(alice)).status_code == 400
    assert client.get(f"{url}/export?format=tex", headers=_token(bob)).status_code == 404

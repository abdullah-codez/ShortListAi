"""M3-T6 done-when: a tailor request is charged, planned (facts, JD, claim map) and parked on its
cards; answers are saved; a skip means "do not claim"; quota and failures behave. The model is a
`FakeModelPort`; the database is real (CI)."""

from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg import AsyncConnection

from shortlist import worker
from shortlist.compile import worker as compile_worker
from shortlist.llm.fake import FakeModelPort
from shortlist.tailor.claim_map import ClaimMapOutput, ModelClaim
from shortlist.tailor.edits import EditsOutput
from shortlist.tailor.facts import FactsOutput, RawFact
from shortlist.tailor.jd import RawRequirement, RequirementsOutput
from shortlist.tailor.role import RoleMatchOutput
from tests.integration import test_api_flow
from tests.integration.test_api_flow import PDF, _run, _token, _upload

pytestmark = pytest.mark.integration
env = test_api_flow.env  # the fixture, shared
JD = "We need an engineer with Kubernetes and Python experience. Preferred: Pinecone."


async def drain(settings: Any, storage: Any, port: FakeModelPort | None) -> None:
    async with await AsyncConnection.connect(settings.database_url or "", autocommit=True) as c:
        while await worker.run_once(c, worker="t", storage=storage, settings=settings, port=port):
            pass
        while await compile_worker.run_once(c, worker="t", storage=storage, settings=settings):
            pass


def first_bullet(client: Any, headers: dict[str, str], doc_id: str) -> tuple[str, str]:
    doc = client.get(f"/v1/documents/{doc_id}", headers=headers).json()
    stack = [doc["tree"]["root"]]
    while stack:
        node = stack.pop(0)
        if node["kind"] == "bullet" and node.get("runs"):
            return node["id"], node["runs"][0]["text"]
        stack.extend(node.get("children", []))
    raise AssertionError("no bullet")


def script(node_id: str, quote: str) -> FakeModelPort:
    return FakeModelPort([
        FactsOutput(facts=[RawFact(node_id=node_id, quote=quote[:30], kind="achievement")]),
        RequirementsOutput(requirements=[
            RawRequirement(text="Kubernetes", priority="must", kind="skill", terms=["Kubernetes"]),
            RawRequirement(text="Python", priority="must", kind="skill", terms=["Python"]),
        ]),
        ClaimMapOutput(items=[
            ModelClaim(requirement_id="q_1", state="confirm", match="adjacent", fact_ids=["f_1"]),
            ModelClaim(requirement_id="q_2", state="gap"),
        ]),
        RoleMatchOutput(posting_title="Engineer", relation="related", reason="r"),
        EditsOutput(ops=[]),
    ])  # fmt: skip


def ready_resume(env: Any) -> tuple[Any, Any, Any, UUID, str, str, dict[str, str]]:
    client, settings, storage, (alice, _bob) = env
    resume_id = _upload(client, alice, PDF.read_bytes()).json()["resume_id"]
    _run(drain(settings, storage, None))
    headers = _token(alice)
    resume = client.get(f"/v1/resumes/{resume_id}", headers=headers).json()
    assert resume["status"] == "ready"
    return client, settings, storage, alice, resume_id, resume["base_document_id"], headers


def usage(settings: Any, user: UUID) -> int:
    with psycopg.connect(settings.database_url) as conn:
        row = conn.execute("select coalesce(sum(tailor_runs), 0) from usage_daily"
                           " where user_id = %s",
                           (user,)).fetchone()  # fmt: skip
    return int(row[0]) if row else 0


def test_plan_parks_on_cards_and_answers_are_saved(env: Any) -> None:
    client, settings, storage, alice, resume_id, doc_id, headers = ready_resume(env)
    node_id, text = first_bullet(client, headers, doc_id)
    made = client.post("/v1/tailor-runs", headers=headers,
                       json={"resume_id": resume_id, "jd_text": JD})  # fmt: skip
    assert made.status_code == 201, made.text
    run_id = made.json()["run_id"]
    assert usage(settings, alice) == 1  # charged with the request
    port = script(node_id, text)
    _run(drain(settings, storage, port))
    run = client.get(f"/v1/tailor-runs/{run_id}", headers=headers).json()
    assert run["status"] == "awaiting_cards"
    assert [c.role for c in port.calls] == ["extract", "extract", "plan", "plan"]  # + role_match
    cards = client.get(f"/v1/tailor-runs/{run_id}/cards", headers=headers).json()["cards"]
    assert [c["key"] for c in cards] == ["keywords", "skill:kubernetes"]  # the picker first (D-88)
    assert [o["term"] for o in cards[0]["options"]] == ["Python"]  # the gap must-have
    assert cards[1]["question"] == "Have you used Kubernetes, even in a side project?"
    # answers are validated, then saved; a wrong type is refused
    bad = client.post(f"/v1/tailor-runs/{run_id}/cards", headers=headers,
                      json={"answers": [{"card_id": "c1", "value": 5}]})  # fmt: skip
    assert bad.status_code == 400
    ok = client.post(f"/v1/tailor-runs/{run_id}/cards", headers=headers,
                     json={"answers": [{"card_id": "c1", "value": True}]})  # fmt: skip
    assert ok.status_code == 202
    again = client.post(f"/v1/tailor-runs/{run_id}/cards", headers=headers,
                        json={"answers": [{"card_id": "c1", "value": True}]})  # fmt: skip
    assert again.status_code == 409  # not queued twice
    _run(drain(settings, storage, port))
    saved = client.get("/v1/profile/answers", headers=headers).json()
    assert [(a["key"], a["value"]) for a in saved] == [("skill:kubernetes", True)]
    # the write stage ran: a tailored document, coverage, and a gap note; the quota stays spent
    final = client.get(f"/v1/tailor-runs/{run_id}", headers=headers).json()
    assert final["status"] == "done", final
    counts = {k: final["coverage"][k] for k in ("must_met", "must_total", "nice_met", "nice_total")}
    assert counts == {"must_met": 1, "must_total": 2, "nice_met": 0, "nice_total": 0}
    if "over_pages" in final["coverage"]:  # with a compiler the fit step reports the page count
        assert final["coverage"]["over_pages"] == 0
    assert [g["requirement"] for g in final["gap_note"]["must"]] == ["Python"]
    doc = client.get(f"/v1/documents/{final['document_id']}", headers=headers).json()
    assert doc["kind"] == "tailored"
    assert [c.role for c in port.calls] == ["extract", "extract", "plan", "plan", "write"]
    assert usage(settings, alice) == 1
    # a saved answer can be changed and deleted
    answer_id = saved[0]["id"]
    assert client.patch(f"/v1/profile/answers/{answer_id}", headers=headers,
                        json={"value": False}).status_code == 200  # fmt: skip
    assert client.delete(f"/v1/profile/answers/{answer_id}", headers=headers).status_code == 204
    assert client.get("/v1/profile/answers", headers=headers).json() == []


def test_a_run_without_a_model_fails_with_a_clear_code_and_refunds(env: Any) -> None:
    client, settings, storage, alice, resume_id, _doc, headers = ready_resume(env)
    run_id = client.post("/v1/tailor-runs", headers=headers,
                         json={"resume_id": resume_id, "jd_text": JD}).json()["run_id"]  # fmt: skip
    _run(drain(settings, storage, None))  # no key in the test settings: no model
    run = client.get(f"/v1/tailor-runs/{run_id}", headers=headers).json()
    assert (run["status"], run["error"]["code"]) == ("failed", "model_unavailable")
    assert usage(settings, alice) == 0


def test_quota_input_limits_and_user_scoping(env: Any) -> None:
    client, _settings, _storage, _alice, resume_id, _doc, headers = ready_resume(env)
    bob = env[3][1]
    body = {"resume_id": resume_id, "jd_text": JD}
    for _ in range(10):
        assert client.post("/v1/tailor-runs", headers=headers, json=body).status_code == 201
    over = client.post("/v1/tailor-runs", headers=headers, json=body)
    assert (over.status_code, over.json()["error"]["code"]) == (429, "quota_exceeded")
    short = client.post("/v1/tailor-runs", headers=headers,
                        json={"resume_id": resume_id, "jd_text": "too short"})  # fmt: skip
    assert short.status_code == 422 or short.status_code == 400
    # another user can't run on, or see, this resume or its runs
    assert client.post("/v1/tailor-runs", headers=_token(bob), json=body).status_code == 404
    run_id = client.post(
        "/v1/tailor-runs", headers=_token(bob), json={"resume_id": resume_id, "jd_text": JD}
    ).status_code
    assert run_id == 404
    missing = client.get("/v1/tailor-runs/00000000-0000-0000-0000-000000000000", headers=headers)
    assert missing.status_code == 404

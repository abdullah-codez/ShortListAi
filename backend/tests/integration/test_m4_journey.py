"""Gate M4 (REVISED.md §8): the whole journey works end to end on the 3 seed job descriptions,
through the real API, worker, compile worker and database. Only the model is a `FakeModelPort`.

upload -> replica ready -> tailor (JD) -> done with a tailored document -> studio: accept a
change, hide, reorder, restyle, undo (revert) -> export. Each step is what the web app calls.
"""

from pathlib import Path
from typing import Any

import pytest
from evals.corpus import load_cases

from shortlist.docmodel.models import ContentTree
from shortlist.llm.fake import FakeModelPort
from shortlist.tailor.card_wording import CardWordingOutput
from shortlist.tailor.claim_map import OWNERSHIP_VERBS, ClaimMapOutput, ModelClaim, card_nodes
from shortlist.tailor.edits import EditsOutput, SupportOutput, SupportResult
from shortlist.tailor.facts import FactsOutput, RawFact, numbers_in
from shortlist.tailor.jd import RawRequirement, RequirementsOutput
from shortlist.tailor.role import RoleMatchOutput
from tests.integration import test_api_flow
from tests.integration.test_api_flow import PDF, _run, _token, _upload
from tests.integration.test_tailor_plan import drain, first_bullet

pytestmark = pytest.mark.integration
env = test_api_flow.env
TAILORING = Path(__file__).resolve().parents[3] / "corpus" / "tailoring"
SEEDS = ["c1-strong-match", "c2-moderate-match", "c3-weak-match"]


def seed_jd(case_id: str) -> str:
    case = next(c for c in load_cases(TAILORING) if c.id == case_id)
    return (TAILORING / case.jd).read_text(encoding="utf-8")


def bullets(node: dict[str, Any]) -> list[dict[str, Any]]:
    found = [node] if node["kind"] == "bullet" else []
    for child in node.get("children", []):
        found += bullets(child)
    return found


@pytest.mark.parametrize("case_id", SEEDS)
def test_the_full_journey(env: Any, case_id: str) -> None:
    client, settings, storage, (alice, _bob) = env
    headers = _token(alice)
    # 1. upload, replica built, resume ready
    resume_id = _upload(client, alice, PDF.read_bytes()).json()["resume_id"]
    _run(drain(settings, storage, None))
    resume = client.get(f"/v1/resumes/{resume_id}", headers=headers).json()
    assert resume["status"] == "ready"
    review = client.get(f"/v1/resumes/{resume_id}/review", headers=headers).json()
    assert review["replica_ready"]
    assert review["replica_pages"]
    assert client.post(f"/v1/resumes/{resume_id}/accept", headers=headers).status_code == 200
    # 2. tailor to the seed job description
    node_id, text = first_bullet(client, headers, resume["base_document_id"])
    rewritten = text.rstrip(".") + " for the team"
    base = client.get(f"/v1/documents/{resume['base_document_id']}", headers=headers).json()
    askable = card_nodes(ContentTree.model_validate(base["tree"]))
    # a metric or ownership card about the bullet is worded by the model first (D-78)
    asked = node_id in askable and (
        OWNERSHIP_VERBS.match(askable[node_id]) is not None or not numbers_in(text[:30])
    )
    wording = [CardWordingOutput(items=[])] if asked else []
    port = FakeModelPort([
        FactsOutput(facts=[RawFact(node_id=node_id, quote=text[:30], kind="achievement")]),
        RequirementsOutput(requirements=[RawRequirement(text="Software engineering experience",
                                                        priority="must", kind="experience")]),
        ClaimMapOutput(items=[ModelClaim(requirement_id="q_1", state="met", match="direct",
                                         fact_ids=["f_1"])]),
        RoleMatchOutput(posting_title="Engineer", relation="related", reason="r"),
        *wording,
        EditsOutput(ops=[{"op_id": "e1", "op": "rewrite_bullet", "node_id": node_id,
                          "text": rewritten, "cites": {"text": ["f_1"]},
                          "reason": "mirrors the job"}]),
        SupportOutput(results=[SupportResult(op_id="e1", supported=True)]),
    ])  # fmt: skip
    made = client.post("/v1/tailor-runs", headers=headers,
                       json={"resume_id": resume_id, "jd_text": seed_jd(case_id)})  # fmt: skip
    assert made.status_code == 201, made.text
    run_id = made.json()["run_id"]
    _run(drain(settings, storage, port))
    run = client.get(f"/v1/tailor-runs/{run_id}", headers=headers).json()
    if run["status"] == "awaiting_cards":  # the user skips every card: "do not claim"
        cards = client.get(f"/v1/tailor-runs/{run_id}/cards", headers=headers).json()["cards"]
        skip = [{"card_id": c["id"], "value": None} for c in cards]
        answered = client.post(f"/v1/tailor-runs/{run_id}/cards", headers=headers,
                               json={"answers": skip})  # fmt: skip
        assert answered.status_code == 202
        _run(drain(settings, storage, port))
        run = client.get(f"/v1/tailor-runs/{run_id}", headers=headers).json()
    assert run["status"] == "done", run
    assert run["coverage"]["must_met"] == 1
    # the ATS match (D-85): before and after, code-computed, and not mixed into coverage
    assert "ats" not in run["coverage"]
    assert "role" not in run["coverage"]
    assert run["role"]["relation"] == "related"  # the scripted role check (D-87)
    before, after = run["ats"]["before"], run["ats"]["after"]
    assert 0 <= before["score"] <= 100
    assert 0 <= after["score"] <= 100
    assert [k["requirement_id"] for k in after["keywords"]] == [
        k["requirement_id"] for k in before["keywords"]
    ]
    # 3. the tailored document: one pending change, compiled preview
    doc_id = run["document_id"]
    doc = client.get(f"/v1/documents/{doc_id}", headers=headers).json()
    assert (doc["kind"], doc["version"], doc["run_id"]) == ("tailored", 1, run_id)
    assert doc["compile_status"] == "ok"
    assert doc["pdf_url"]
    assert doc["layout_map"]
    assert [(c["op_id"], c["status"]) for c in doc["changes"]] == [("e1", "pending")]
    # 4. studio edits, as the web app sends them
    url = f"/v1/documents/{doc_id}"
    v = doc["version"]

    def patch(ops: list[dict[str, Any]]) -> int:
        nonlocal v
        r = client.patch(url, headers=headers, json={"base_version": v, "ops": ops})
        assert r.status_code == 200, r.text
        v = r.json()["version"]
        _run(drain(settings, storage, None))
        return v

    patch([{"op": "accept_change", "op_id": "e1"}])
    all_bullets = bullets(doc["tree"]["root"])
    patch([{"op": "edit_runs", "node_id": all_bullets[1]["id"],
            "runs": [{"text": "Edited by hand in the studio"}]}])  # fmt: skip
    patch([{"op": "hide", "node_id": all_bullets[2]["id"]}])
    patch([{"op": "set_style", "style": {"fonts": {"base_size_pt": 10}}}])
    after = client.get(url, headers=headers).json()
    assert after["compile_status"] == "ok"
    assert after["version"] == v
    hidden = [b for b in bullets(after["tree"]["root"]) if b.get("hidden")]
    assert [b["id"] for b in hidden] == [all_bullets[2]["id"]]
    # 5. undo is a revert to an earlier version, which compiles again
    reverted = client.post(f"{url}/revert", headers=headers, json={"to_version": 1})
    assert reverted.status_code == 200
    _run(drain(settings, storage, None))
    back = client.get(url, headers=headers).json()
    assert back["tree"] == client.get(f"{url}?version=1", headers=headers).json()["tree"]
    assert back["compile_status"] == "ok"
    # 6. export
    assert client.get(f"{url}/export?format=tex", headers=headers).status_code == 200
    pdf = client.get(f"{url}/export?format=pdf", headers=headers, follow_redirects=False)
    assert pdf.status_code == 302

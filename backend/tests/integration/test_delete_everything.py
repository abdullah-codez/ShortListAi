"""`DELETE /resumes/{id}` removes everything made from the resume (SECURITY.md → Delete
endpoints, DATA_MODEL.md → Retention; ROADMAP M5-T1): the upload and page images, every
document's compiled outputs, and every row (documents, versions, facts, tailor runs with their
JD and context, jobs and run events). Other resumes and other users are untouched.
"""

from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg import AsyncConnection

from shortlist import worker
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
JD = "Backend engineer. Must have software engineering experience. Python preferred."

# Every table that holds a resume's data, and how a row points at it.
ROWS = {
    "resumes": "id = any(%(resumes)s)",
    "documents": "resume_id = any(%(resumes)s)",
    "document_versions": "document_id = any(%(docs)s)",
    "facts": "resume_id = any(%(resumes)s)",
    "tailor_runs": "resume_id = any(%(resumes)s)",
    "jobs": "payload->>'resume_id' = any(%(resume_texts)s)"
    " or payload->>'run_id' = any(%(run_texts)s) or payload->>'document_id' = any(%(doc_texts)s)",
    "run_events": "run_id = any(%(runs)s) or document_id = any(%(docs)s)",
}


def counts(db: str, resumes: list[UUID], docs: list[UUID], runs: list[UUID]) -> dict[str, int]:
    params = {
        "resumes": resumes, "docs": docs, "runs": [*resumes, *runs],
        "resume_texts": [str(r) for r in resumes], "doc_texts": [str(d) for d in docs],
        "run_texts": [str(r) for r in [*resumes, *runs]],
    }  # fmt: skip
    with psycopg.connect(db) as conn:
        return {
            table: conn.execute(f"select count(*) from {table} where {where}", params).fetchone()[0]  # type: ignore[index]
            for table, where in ROWS.items()
        }


def files_under(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def tailored(client: Any, settings: Any, storage: Any, user: UUID) -> dict[str, Any]:
    """Upload, ingest, accept and tailor one resume (the model is a FakeModelPort)."""
    headers = _token(user)
    resume_id = _upload(client, user, PDF.read_bytes()).json()["resume_id"]
    _run(drain(settings, storage, None))
    resume = client.get(f"/v1/resumes/{resume_id}", headers=headers).json()
    assert resume["status"] == "ready"
    assert client.post(f"/v1/resumes/{resume_id}/accept", headers=headers).status_code == 200
    node_id, text = first_bullet(client, headers, resume["base_document_id"])
    base = client.get(f"/v1/documents/{resume['base_document_id']}", headers=headers).json()
    askable = card_nodes(ContentTree.model_validate(base["tree"]))
    asked = node_id in askable and (
        OWNERSHIP_VERBS.match(askable[node_id]) is not None or not numbers_in(text[:30])
    )
    port = FakeModelPort([
        FactsOutput(facts=[RawFact(node_id=node_id, quote=text[:30], kind="achievement")]),
        RequirementsOutput(requirements=[RawRequirement(text="Software engineering experience",
                                                        priority="must", kind="experience")]),
        ClaimMapOutput(items=[ModelClaim(requirement_id="q_1", state="met", match="direct",
                                         fact_ids=["f_1"])]),
        RoleMatchOutput(posting_title="Engineer", relation="related", reason="r"),
        *([CardWordingOutput(items=[])] if asked else []),
        EditsOutput(ops=[{"op_id": "e1", "op": "rewrite_bullet", "node_id": node_id,
                          "text": text.rstrip(".") + " for the team", "cites": {"text": ["f_1"]},
                          "reason": "mirrors the job"}]),
        SupportOutput(results=[SupportResult(op_id="e1", supported=True)]),
    ])  # fmt: skip
    made = client.post("/v1/tailor-runs", headers=headers,
                       json={"resume_id": resume_id, "jd_text": JD})  # fmt: skip
    assert made.status_code == 201, made.text
    _run(drain(settings, storage, port))
    run_id = made.json()["run_id"]
    run = client.get(f"/v1/tailor-runs/{run_id}", headers=headers).json()
    if run["status"] == "awaiting_cards":
        cards = client.get(f"/v1/tailor-runs/{run_id}/cards", headers=headers).json()["cards"]
        skip = [{"card_id": c["id"], "value": None} for c in cards]
        client.post(f"/v1/tailor-runs/{run_id}/cards", headers=headers, json={"answers": skip})
        _run(drain(settings, storage, port))
        run = client.get(f"/v1/tailor-runs/{run_id}", headers=headers).json()
    assert run["status"] == "done", run
    docs = [UUID(d["id"]) for d in client.get("/v1/documents", headers=headers).json()
            if d["resume_id"] == resume_id]  # fmt: skip
    return {"resume": UUID(resume_id), "run": UUID(run_id), "docs": docs}


def test_delete_removes_every_file_and_row_and_nothing_else(env: Any) -> None:
    client, settings, storage, (alice, bob) = env
    db = settings.database_url
    gone = tailored(client, settings, storage, alice)
    kept = tailored(client, settings, storage, bob)
    assert gone["docs"]
    root = settings.storage_local_dir
    upload_dir = root / "uploads" / str(alice) / str(gone["resume"])
    output_dirs = [root / "outputs" / str(alice) / str(d) for d in gone["docs"]]
    assert files_under(upload_dir)
    assert any(files_under(d) for d in output_dirs)
    before = counts(db, [gone["resume"]], gone["docs"], [gone["run"]])
    assert before["resumes"] == before["tailor_runs"] == 1
    assert before["document_versions"] > 0
    assert before["facts"] > 0
    assert before["run_events"] > 0
    other = counts(db, [kept["resume"]], kept["docs"], [kept["run"]])
    other_files = files_under(root / "uploads" / str(bob)) + files_under(
        root / "outputs" / str(bob)
    )

    # another user can't delete it, and gets the same 404 as for a resume that doesn't exist
    assert client.delete(f"/v1/resumes/{gone['resume']}", headers=_token(bob)).status_code == 404
    assert counts(db, [gone["resume"]], gone["docs"], [gone["run"]]) == before

    deleted = client.delete(f"/v1/resumes/{gone['resume']}", headers=_token(alice))
    assert deleted.status_code == 204
    assert counts(db, [gone["resume"]], gone["docs"], [gone["run"]]) == dict.fromkeys(ROWS, 0)
    assert not files_under(upload_dir)
    assert not any(files_under(d) for d in output_dirs)
    headers = _token(alice)
    assert client.get(f"/v1/resumes/{gone['resume']}", headers=headers).status_code == 404
    for doc in gone["docs"]:
        assert client.get(f"/v1/documents/{doc}", headers=headers).status_code == 404
    assert client.get(f"/v1/tailor-runs/{gone['run']}", headers=headers).status_code == 404
    assert client.delete(f"/v1/resumes/{gone['resume']}", headers=headers).status_code == 404

    # bob's resume is untouched
    assert counts(db, [kept["resume"]], kept["docs"], [kept["run"]]) == other
    assert (
        files_under(root / "uploads" / str(bob)) + files_under(root / "outputs" / str(bob))
        == other_files
    )


async def ingest_only(settings: Any, storage: Any) -> None:
    """Run the job worker but not the compile worker, so the version's compile stays queued."""
    async with await AsyncConnection.connect(settings.database_url or "", autocommit=True) as c:
        while await worker.run_once(c, worker="t", storage=storage, settings=settings, port=None):
            pass


def test_delete_with_a_compile_still_queued_drops_the_job_and_its_latex(env: Any) -> None:
    client, settings, storage, (alice, _bob) = env
    headers = _token(alice)
    resume_id = _upload(client, alice, PDF.read_bytes()).json()["resume_id"]
    _run(ingest_only(settings, storage))
    with psycopg.connect(settings.database_url) as conn:
        queued = conn.execute(
            "select count(*) from jobs where kind = 'compile' and status = 'queued'"
        ).fetchone()
    assert queued is not None
    assert queued[0] >= 1
    assert client.delete(f"/v1/resumes/{resume_id}", headers=headers).status_code == 204
    with psycopg.connect(settings.database_url) as conn:
        left = conn.execute("select count(*) from jobs where status = 'queued'").fetchone()
    assert left == (0,)

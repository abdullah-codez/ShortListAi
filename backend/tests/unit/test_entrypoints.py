"""Every Makefile entry point runs on empty code (M0-T1)."""

import json
from pathlib import Path

import pytest
from evals import replica as eval_replica
from evals import tailor as eval_tailor
from fastapi.testclient import TestClient
from pydantic import BaseModel

from shortlist import worker
from shortlist.api.app import app
from shortlist.api.export_schema import build_schema, write_schema
from tests.paths import REPO_ROOT


def test_job_worker_fails_loudly_without_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """M1-T10: the worker runs ingest now, so it needs DATABASE_URL (no implicit default)."""
    from shortlist.config import Settings

    monkeypatch.setattr(worker, "get_settings", lambda: Settings(_env_file=None, database_url=None))
    assert worker.HANDLED_KINDS == ("ingest", "tailor", "resume_cards")
    assert worker.main([]) == 1


def test_api_app_serves_openapi() -> None:
    response = TestClient(app).get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "ShortListAI API"


def test_export_schema_is_deterministic(tmp_path: Path) -> None:
    out = tmp_path / "schema.json"
    write_schema(out)
    first = out.read_bytes()
    write_schema(out)
    assert out.read_bytes() == first
    assert {"ErrorEnvelope", "ErrorBody"} <= set(json.loads(first)["$defs"])


def test_export_schema_includes_registered_models() -> None:
    class Example(BaseModel):
        name: str

    schema = build_schema([Example])
    assert schema["$defs"]["Example"]["properties"]["name"]["type"] == "string"


def test_eval_runners_run_on_committed_inputs(capsys: pytest.CaptureFixture[str]) -> None:
    manifest = REPO_ROOT / "corpus" / "replica" / "manifest.yaml"
    assert eval_replica.main(["--manifest", str(manifest), "--validate-only"]) == 0
    assert "manifest valid" in capsys.readouterr().out
    assert eval_tailor.main(["--cases", str(REPO_ROOT / "corpus" / "tailoring")]) == 0  # stub
    assert "NOT IMPLEMENTED" in capsys.readouterr().out


def test_eval_stubs_reject_missing_inputs(tmp_path: Path) -> None:
    assert eval_replica.main(["--manifest", str(tmp_path / "none.yaml")]) == 2
    assert eval_tailor.main(["--cases", str(tmp_path / "none")]) == 2

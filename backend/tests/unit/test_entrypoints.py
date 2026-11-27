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
from shortlist.compile import worker as compile_worker
from shortlist.compile.warmup import warmup_command

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_job_worker_exits_cleanly() -> None:
    assert worker.main() == 0


def test_compile_worker_exits_cleanly() -> None:
    assert compile_worker.main() == 0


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
    assert json.loads(first)["$defs"] == {}


def test_export_schema_includes_registered_models() -> None:
    class Example(BaseModel):
        name: str

    schema = build_schema([Example])
    assert schema["$defs"]["Example"]["properties"]["name"]["type"] == "string"


def test_warmup_always_uses_untrusted(tmp_path: Path) -> None:
    argv = warmup_command("tectonic", tmp_path / "w.tex", tmp_path)
    assert "--untrusted" in argv
    assert not any("shell-escape" in a for a in argv)


def test_eval_stubs_run_on_committed_inputs(capsys: pytest.CaptureFixture[str]) -> None:
    manifest = REPO_ROOT / "corpus" / "replica" / "manifest.yaml"
    assert eval_replica.main(["--manifest", str(manifest)]) == 0
    assert eval_tailor.main(["--cases", str(REPO_ROOT / "corpus" / "tailoring")]) == 0
    assert "NOT IMPLEMENTED" in capsys.readouterr().out


def test_eval_stubs_reject_missing_inputs(tmp_path: Path) -> None:
    assert eval_replica.main(["--manifest", str(tmp_path / "none.yaml")]) == 2
    assert eval_tailor.main(["--cases", str(tmp_path / "none")]) == 2

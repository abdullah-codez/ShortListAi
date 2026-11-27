import subprocess
from pathlib import Path

import pytest

from shortlist.compile.tectonic import tectonic_command
from shortlist.compile.warmup import WARMUP_TEX

pytestmark = pytest.mark.integration


def test_warmup_document_compiles_untrusted(tectonic_bin: str, tmp_path: Path) -> None:
    tex = tmp_path / "warmup.tex"
    tex.write_text(WARMUP_TEX, encoding="utf-8")
    result = subprocess.run(
        tectonic_command(tectonic_bin, tex, tmp_path),
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert (tmp_path / "warmup.pdf").read_bytes().startswith(b"%PDF")

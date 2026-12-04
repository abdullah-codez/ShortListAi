"""Compile worker parts without services (M1-T4): primitive scan, minimal env, PNG, storage."""

import copy
import struct
import zlib
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile import worker as compile_worker
from shortlist.compile.pages import PNG_SIGNATURE, png_bytes
from shortlist.compile.scan import FORBIDDEN, scan
from shortlist.config import Settings, compile_env
from shortlist.docmodel.models import StyleSpec
from shortlist.store.storage import LocalStorage, StorageError, object_path, output_prefix
from tests import jakes_sample


@pytest.mark.parametrize(
    "tex",
    [
        r"\immediate\write18{rm -rf /}",
        r"\input{/etc/passwd}",
        r"\include{../secret}",
        r"\openin5=/etc/hosts",
        r"\openout3=x.tex",
        r"\catcode`\@=11",
        r"\csname write18\endcsname",
        r"\expandafter\x",
        r"\scantokens{x}",
        r"\directlua{os.execute('x')}",
        r"\special{pdf:x}",
        r"\includegraphics{/etc/x.png}",
        r"x ^^5cwrite18",
    ],
)
def test_forbidden_constructs_are_found(tex: str) -> None:
    assert scan("ok\n" + tex)[0].line == 2


@pytest.mark.parametrize(
    "tex",
    [
        r"50\% of revenue \textbf{grew}",
        r"\inputfoo is a different word",
        r"\href{https://x.com/a\_b}{\underline{x}}",
    ],
)
def test_ordinary_latex_passes(tex: str) -> None:
    assert scan(tex) == []


def test_an_escaped_percent_doesnt_hide_the_rest_of_the_line() -> None:
    assert [v.what for v in scan(r"100\% \input{x}")] == [r"\input"]
    # comments are scanned too: \url{a%} or \verb|%| make TeX read past the %
    assert [v.what for v in scan(r"100\\% \input{x}")] == [r"\input"]
    assert [v.what for v in scan(r"% \input{/etc/passwd}")] == [r"\input"]


@pytest.mark.parametrize("variant", range(3))
def test_adapter_output_passes_the_scan(variant: int) -> None:
    style = copy.deepcopy(jakes_sample.style_data())
    if variant == 1:
        style["heading"] = {"case": "upper", "bold": True, "rule": "above"}
        style["bullets"] = {"glyph": chr(0x25AA)}
        style["links"] = {"style": "colored"}
    if variant == 2:
        style["fonts"]["heading"] = {"family": "lato", "match": "chosen"}
        style["heading"] = {**style["heading"], "case": "as_is"}  # Lato has no small caps
        style["fonts"]["name"] = {"family": "xcharter", "match": "chosen"}
    tex = JakesAdapter().render(jakes_sample.tree(), StyleSpec.model_validate(style)).tex
    assert scan(tex) == []


def test_scan_list_covers_the_security_spec() -> None:
    assert {"write18", "input", "include", "openin", "openout", "catcode"} <= FORBIDDEN


def test_compile_env_is_minimal_and_untrusted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret")
    monkeypatch.setenv("PATH", "/usr/bin")
    env = compile_env()
    assert env["TECTONIC_UNTRUSTED_MODE"] == "1"
    assert env["PATH"] == "/usr/bin"
    assert "DATABASE_URL" not in env
    assert "DEEPSEEK_API_KEY" not in env


def test_png_encoder_round_trips() -> None:
    image = ((np.arange(6 * 4 * 3).reshape(6, 4, 3) * 3) % 256).astype(np.uint8)
    data = png_bytes(image)
    assert data.startswith(PNG_SIGNATURE)
    length = struct.unpack(">I", data[8:12])[0]
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height, length) == (4, 6, 13)
    idat_at = data.index(b"IDAT")
    idat_len = struct.unpack(">I", data[idat_at - 4 : idat_at])[0]
    raw = zlib.decompress(data[idat_at + 4 : idat_at + 4 + idat_len])
    rows = np.frombuffer(raw, dtype=np.uint8).reshape(6, 1 + 4 * 3)
    assert (rows[:, 0] == 0).all()
    assert (rows[:, 1:].reshape(6, 4, 3) == image).all()
    with pytest.raises(ValueError, match="unsupported image shape"):
        png_bytes(np.zeros((2, 2, 4), dtype=np.uint8))


def test_local_storage_layout_and_path_safety(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    user, doc = UUID(int=1), UUID(int=2)
    prefix = output_prefix(user, doc, 3)
    assert prefix == f"{user}/{doc}/v3"
    storage.put("outputs", f"{prefix}/resume.pdf", b"%PDF", "application/pdf")
    assert storage.get("outputs", f"{prefix}/resume.pdf") == b"%PDF"
    assert (tmp_path / "outputs" / str(user) / str(doc) / "v3" / "resume.pdf").is_file()
    for bad in ("../x", "a/../../b", "/abs", ".hidden", "a\\b"):
        with pytest.raises(StorageError):
            storage.put("outputs", bad, b"x", "text/plain")
    with pytest.raises(StorageError):
        object_path("ok", "..")
    with pytest.raises(StorageError, match="no object"):
        storage.get("outputs", f"{prefix}/missing.pdf")


def test_worker_main_fails_cleanly_without_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        compile_worker, "get_settings", lambda: Settings(_env_file=None, database_url=None)
    )
    assert compile_worker.main(["--once"]) == 1


def test_limits_are_the_security_spec_values() -> None:
    assert compile_worker.MAX_PAGES == 4
    assert compile_worker.MAX_OUTPUT_BYTES == 10 * 1024 * 1024
    assert Settings(_env_file=None).compile_timeout_s == 20


@pytest.mark.parametrize("variant", range(4))
def test_generic_adapter_output_passes_the_scan(variant: int) -> None:
    from shortlist.adapters.generic.presets import preset_style, presets
    from shortlist.adapters.generic.render import GenericAdapter

    style = preset_style(sorted(presets())[variant % 2]).model_dump(mode="json")
    if variant >= 2:
        style["heading"] = {**style["heading"], "case": "upper", "rule": "above"}
        style["bullets"] = {**style["bullets"], "glyph": chr(0x25AA), "size_pt": 9}
        style["links"] = {**style["links"], "style": "colored"}
    tex = GenericAdapter().render(jakes_sample.tree(), StyleSpec.model_validate(style)).tex
    assert scan(tex) == []

"""compile/tectonic.py without running Tectonic: argv, error parsing, missing binary (R8)."""

from pathlib import Path

import pytest

from shortlist.compile.tectonic import (
    CompileFailed,
    FailureKind,
    compile_tex,
    parse_failure,
    tectonic_command,
)


def test_argv_is_untrusted_with_synctex_and_never_shell_escape(tmp_path: Path) -> None:
    argv = tectonic_command("tectonic", tmp_path / "main.tex", tmp_path)
    assert argv[:3] == ["tectonic", "--untrusted", "--synctex"]
    assert not any(a.startswith("-Z") or "shell-escape" in a for a in argv)


def test_only_cached_adds_the_flag_and_is_off_by_default(tmp_path: Path) -> None:
    assert "--only-cached" not in tectonic_command("tectonic", tmp_path / "main.tex", tmp_path)
    argv = tectonic_command("tectonic", tmp_path / "main.tex", tmp_path, only_cached=True)
    assert "--only-cached" in argv
    assert argv[-1] == str(tmp_path / "main.tex")


def test_r8_reports_tectonics_own_error_with_line() -> None:
    stderr = (
        "note: Running TeX ...\n"
        "error: main.tex:5: Undefined control sequence\n"
        "error: halted on potentially-recoverable error as specified\n"
    )
    assert parse_failure(stderr) == ("Undefined control sequence", 5)


def test_r8_error_without_a_line() -> None:
    stderr = "note: x\nerror: something went wrong\n"
    assert parse_failure(stderr) == ("something went wrong", None)


def test_r8_no_error_line_falls_back_to_last_output_line() -> None:
    assert parse_failure("warning: a\nfinal words\n") == ("final words", None)
    assert parse_failure("") == ("Tectonic produced no PDF", None)


def test_missing_binary_is_a_typed_failure() -> None:
    with pytest.raises(CompileFailed) as excinfo:
        compile_tex("x", tectonic="shortlist-no-such-tectonic-binary", timeout_s=5)
    assert excinfo.value.kind is FailureKind.TECTONIC_MISSING

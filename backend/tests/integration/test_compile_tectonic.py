"""compile/tectonic.py against real Tectonic: success, errors, timeout, isolation, link targets."""

import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from shortlist.adapters.escape import escape_latex, href_target
from shortlist.compile.tectonic import CompileFailed, FailureKind, compile_tex
from tests.pdfprobe import link_targets, page_count

pytestmark = pytest.mark.integration

TIMEOUT_S = 120  # generous: a cold bundle cache fetches files on first use


def _doc(body: str, preamble: str = "") -> str:
    return (
        "\\documentclass{article}\n"
        + preamble
        + "\\begin{document}\n"
        + body
        + "\n\\end{document}\n"
    )


def test_success_returns_pdf_and_synctex(tectonic_bin: str) -> None:
    out = compile_tex(_doc("Hello."), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    assert out.pdf.startswith(b"%PDF")
    assert out.synctex_gz[:2] == b"\x1f\x8b"  # gzip


def test_latex_error_reports_message_and_line(tectonic_bin: str) -> None:
    tex = "\\documentclass{article}\n\\begin{document}\nfine\n\n\\undefinedmacro\n\\end{document}\n"
    with pytest.raises(CompileFailed) as excinfo:
        compile_tex(tex, tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    failure = excinfo.value
    assert failure.kind is FailureKind.LATEX_ERROR
    assert failure.line == 5
    assert "Undefined control sequence" in failure.message


def test_timeout_is_a_typed_failure(tectonic_bin: str) -> None:
    compile_tex(_doc("warm"), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)  # bundle warm first
    with pytest.raises(CompileFailed) as excinfo:
        compile_tex(_doc("\\def\\x{\\x}\\x"), tectonic=tectonic_bin, timeout_s=3)
    assert excinfo.value.kind is FailureKind.TIMEOUT


def test_r7_a_failed_compile_never_returns_an_earlier_pdf(tectonic_bin: str) -> None:
    compile_tex(_doc("good"), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    with pytest.raises(CompileFailed):
        compile_tex(_doc("\\undefinedmacro"), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)


def test_r6_concurrent_compiles_do_not_collide(tectonic_bin: str) -> None:
    pages = [1, 3, 2, 4, 1, 3]
    docs = [_doc("\n\\newpage\n".join(f"page {i}" for i in range(n))) for n in pages]
    with ThreadPoolExecutor(max_workers=len(docs)) as pool:
        outputs = list(
            pool.map(lambda t: compile_tex(t, tectonic=tectonic_bin, timeout_s=TIMEOUT_S), docs)
        )
    assert [page_count(o.pdf) for o in outputs] == pages


def test_r2_link_targets_survive_into_the_pdf(tectonic_bin: str) -> None:
    urls = {
        "https://x.com/a_b~c{d}e^f$g&h#frag": "https://x.com/a_b~c%7Bd%7De%5Ef%24g&h#frag",
        "https://x.com/50%25/q?x=1&y=2": "https://x.com/50%25/q?x=1&y=2",
        "github.com/jane-doe": "https://github.com/jane-doe",
        "mailto:jane_doe@example.com": "mailto:jane_doe@example.com",
    }
    # Links both at top level and inside a macro argument (how templates use them), where a
    # bare % or # would break the document.
    preamble = "\\usepackage[hidelinks]{hyperref}\n\\newcommand{\\lnk}[2]{\\href{#1}{#2}}\n"
    body = []
    for url in urls:
        target = href_target(url)
        assert target is not None
        body.append(f"\\href{{{target}}}{{{escape_latex(url)}}}\n")
        body.append(f"\\lnk{{{target}}}{{{escape_latex(url)}}}\n")
    out = compile_tex(_doc("\n".join(body), preamble), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    expected = [decoded for decoded in urls.values() for _ in range(2)]
    assert sorted(link_targets(out.pdf)) == sorted(expected)


def test_escaped_breaks_and_specials_compile(tectonic_bin: str) -> None:
    breaks = "".join(chr(c) for c in (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x85, 0x2028, 0x2029))
    text = "a" + breaks + r"b \ & % $ # _ { } ~ ^ end"
    out = compile_tex(_doc(escape_latex(text)), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    assert out.pdf.startswith(b"%PDF")


def test_mailto_query_and_tel_targets_survive(tectonic_bin: str) -> None:
    urls = {
        "mailto:jane@example.com?subject=Hello there&cc=b@example.com": (
            "mailto:jane@example.com?subject=Hello%20there&cc=b@example.com"
        ),
        "tel:+1 (555) 010-0100": "tel:+1%20(555)%20010-0100",
    }
    preamble = r"\usepackage[hidelinks]{hyperref}" + "\n" + r"\newcommand{\lnk}[2]{\href{#1}{#2}}"
    body = []
    for url in urls:
        target = href_target(url)
        assert target is not None
        body.append(r"\lnk{" + target + "}{link}")
    out = compile_tex(_doc("\n".join(body), preamble), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    assert sorted(link_targets(out.pdf)) == sorted(urls.values())


def test_d41_work_directory_is_removed_on_every_path(
    tectonic_bin: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    compile_tex(_doc("ok"), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    with pytest.raises(CompileFailed):
        compile_tex(_doc(r"\undefinedmacro"), tectonic=tectonic_bin, timeout_s=TIMEOUT_S)
    with pytest.raises(CompileFailed):
        compile_tex(_doc(r"\def\x{\x}\x"), tectonic=tectonic_bin, timeout_s=3)
    assert list(tmp_path.iterdir()) == []

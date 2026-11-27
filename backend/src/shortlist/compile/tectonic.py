# Ported from v1 backend/renderer/latex_renderer.py@v1-final
"""Run Tectonic on one LaTeX document (docs/SECURITY.md → Compile sandbox).

Ported from v1 `renderer/latex_renderer.py` with its fixes (docs/MIGRATION_FROM_V1.md):

- R6/R7: every compile runs in a fresh temporary directory that is deleted afterwards (D-41).
  Two compiles never share files, and a failed compile can't return an earlier PDF.
- R8: a failure reports Tectonic's own error (kind, message, `.tex` line), never a guess.
- Always `--untrusted` (not in v1) and `--synctex`. Never `-Z shell-escape`.

The job loop, output limits and page images come in M1-T4.
"""

import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath

TEX_NAME = "main.tex"
_ERROR_LINE = re.compile(r"^error: (?P<file>[^\n:]+\.tex):(?P<line>\d+): (?P<message>.+)$", re.M)
_ANY_ERROR = re.compile(r"^error: (?P<message>.+)$", re.M)
# Enough for Tectonic's last few error blocks; the full log can be several MB.
LOG_TAIL_CHARS = 4000


class FailureKind(StrEnum):
    LATEX_ERROR = "latex_error"
    TIMEOUT = "timeout"
    TECTONIC_MISSING = "tectonic_missing"
    FORBIDDEN_PRIMITIVE = "forbidden_primitive"  # compile/scan.py
    TOO_LARGE = "too_large"  # SECURITY.md: outputs over 10 MB fail
    TOO_MANY_PAGES = "too_many_pages"  # SECURITY.md: more than 4 pages fails


class CompileFailed(Exception):
    """Tectonic produced no PDF. `line` is the 1-based `.tex` line when Tectonic reports one.

    `message` and `log_tail` can echo document text ("Missing character: ..."). Treat them as
    user content: show them to the user, never log them.
    """

    def __init__(
        self, kind: FailureKind, message: str, *, line: int | None = None, log_tail: str = ""
    ) -> None:
        super().__init__(f"{kind}: {message}" + (f" (line {line})" if line else ""))
        self.kind = kind
        self.message = message
        self.line = line
        self.log_tail = log_tail


@dataclass(frozen=True)
class CompileOutput:
    pdf: bytes
    synctex_gz: bytes


def tectonic_command(tectonic: str, tex_path: Path, outdir: Path) -> list[str]:
    """The only Tectonic argv in the codebase (the compile worker and `make setup`'s warm-up)."""
    return [tectonic, "--untrusted", "--synctex", "--outdir", str(outdir), str(tex_path)]


def parse_failure(stderr: str) -> tuple[str, int | None]:
    """Tectonic's first error as (message, line), e.g. `error: main.tex:5: Undefined ...`."""
    located = _ERROR_LINE.search(stderr)
    if located:
        return located.group("message").strip(), int(located.group("line"))
    general = _ANY_ERROR.search(stderr)
    if general:
        return general.group("message").strip(), None
    tail = stderr.strip().splitlines()
    return (tail[-1] if tail else "Tectonic produced no PDF"), None


# Job-relative asset names: plain segments, no leading dots, no drive letters or backslashes.
_ASSET_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._\-]*(/[A-Za-z0-9_][A-Za-z0-9._\-]*)*$")


def _safe_relative(name: str) -> PurePosixPath:
    """Validate an asset name. Anything named `main.*` is reserved for the compile itself."""
    rel = PurePosixPath(name)
    if not _ASSET_NAME.match(name) or rel.parts[0].casefold().startswith("main."):
        raise ValueError(f"asset name must be a relative path inside the job: {name!r}")
    return rel


def compile_tex(
    tex: str,
    *,
    tectonic: str,
    timeout_s: float,
    assets: Mapping[str, Path] | None = None,
    env: Mapping[str, str] | None = None,
) -> CompileOutput:
    """Compile `tex` and return the PDF and SyncTeX data, or raise `CompileFailed`.

    `assets` maps a relative name in the job directory to a file to copy there first (for example
    `fonts/lmroman10-regular.otf`), so documents load fonts by relative path and never by system
    lookup or a path outside the job.
    """
    with tempfile.TemporaryDirectory(prefix="shortlist-compile-") as tmp:
        workdir = Path(tmp)
        for name, source in (assets or {}).items():
            target = workdir.joinpath(*_safe_relative(name).parts)
            if not target.resolve().is_relative_to(workdir.resolve()):
                raise ValueError(f"asset name must be a relative path inside the job: {name!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        tex_path = workdir / TEX_NAME
        tex_path.write_text(tex, encoding="utf-8", newline="\n")
        try:
            result = subprocess.run(  # noqa: S603 - fixed argv; the document is a file, not argv
                tectonic_command(tectonic, tex_path, workdir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                check=False,
                cwd=workdir,
                env=dict(env) if env is not None else None,
            )
        except FileNotFoundError as exc:
            raise CompileFailed(
                FailureKind.TECTONIC_MISSING, f"Tectonic not found: {tectonic}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise CompileFailed(FailureKind.TIMEOUT, f"compile exceeded {timeout_s:g} s") from exc

        pdf_path = workdir / "main.pdf"
        if result.returncode != 0 or not pdf_path.is_file():
            message, line = parse_failure(result.stderr)
            raise CompileFailed(
                FailureKind.LATEX_ERROR,
                message,
                line=line,
                log_tail=result.stderr[-LOG_TAIL_CHARS:],
            )
        synctex = workdir / "main.synctex.gz"
        if not synctex.is_file():  # the layout map needs it; never hand back a PDF without it
            raise CompileFailed(FailureKind.LATEX_ERROR, "Tectonic wrote no SyncTeX data")
        return CompileOutput(pdf=pdf_path.read_bytes(), synctex_gz=synctex.read_bytes())

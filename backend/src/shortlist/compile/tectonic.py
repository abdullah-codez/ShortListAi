# Ported from v1 backend/renderer/latex_renderer.py@v1-final
"""Run Tectonic on one LaTeX document (docs/SECURITY.md → Compile sandbox).

Ported from v1 `renderer/latex_renderer.py` with its fixes (docs/MIGRATION_FROM_V1.md):

- R6/R7: every compile runs in a fresh temporary directory that is deleted afterwards (D-41).
  Two compiles never share files, and a failed compile can't return an earlier PDF.
- R8: a failure reports Tectonic's own error (kind, message, `.tex` line), never a guess.
- Always `--untrusted` (not in v1) and `--synctex`. Never `-Z shell-escape`.

On Linux the process also gets CPU, memory and file-size limits (`ProcessLimits`, D-54); the
container sandbox adds the rest (SECURITY.md, ROADMAP M5-T1). Messages never carry the
job's temp path.
"""

import re
import shutil
import subprocess
import sys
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
class ProcessLimits:
    """Per-compile limits for the Tectonic process (POSIX rlimits, applied on Linux only)."""

    memory_mb: int = 1024  # address space; Tectonic needs ~300 MB for a resume
    file_mb: int = 64  # the largest file it may write
    cpu_s: int = 30  # CPU seconds, a backstop behind the wall-clock timeout


def _apply_limits(pid: int, limits: ProcessLimits) -> None:
    if sys.platform == "linux":
        import resource

        mb = 1024 * 1024
        resource.prlimit(pid, resource.RLIMIT_AS, (limits.memory_mb * mb,) * 2)
        resource.prlimit(pid, resource.RLIMIT_FSIZE, (limits.file_mb * mb,) * 2)
        resource.prlimit(pid, resource.RLIMIT_CPU, (limits.cpu_s,) * 2)


def _without_paths(text: str, workdir: Path) -> str:
    """`text` with the job directory removed (users must not see server paths)."""
    for form in {
        str(workdir),
        str(workdir.resolve()),
        workdir.as_posix(),
        workdir.resolve().as_posix(),
    }:
        text = text.replace(form + "\\", "").replace(form + "/", "").replace(form, ".")
    return text


@dataclass(frozen=True)
class CompileOutput:
    pdf: bytes
    synctex_gz: bytes
    aux: str = ""  # main.aux: the layout marks' positions (compile/layout.py, D-56)


def tectonic_command(
    tectonic: str, tex_path: Path, outdir: Path, *, only_cached: bool = False
) -> list[str]:
    """The only Tectonic argv in the codebase (the compile worker and `make setup`'s warm-up).

    `--keep-intermediates` keeps `main.aux`, where the layout marks land; the job directory is
    deleted afterwards anyway. `only_cached` (`--only-cached`) uses the baked-in bundle and never
    the network (the compiler container, D-84)."""
    return [
        tectonic, "--untrusted", "--synctex", "--keep-intermediates",
        *(["--only-cached"] if only_cached else []),
        "--outdir", str(outdir), str(tex_path),
    ]  # fmt: skip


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
    limits: ProcessLimits | None = None,
    only_cached: bool = False,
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
            proc = subprocess.Popen(  # noqa: S603 - fixed argv; the document is a file, not argv
                tectonic_command(tectonic, tex_path, workdir, only_cached=only_cached),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=workdir,
                env=dict(env) if env is not None else None,
            )
        except FileNotFoundError as exc:  # an operational problem, not the document's
            raise CompileFailed(FailureKind.TECTONIC_MISSING, "Tectonic not found") from exc
        with proc:
            try:
                _apply_limits(proc.pid, limits or ProcessLimits())
                _, stderr = proc.communicate(timeout=timeout_s)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                proc.communicate()
                raise CompileFailed(
                    FailureKind.TIMEOUT, f"compile exceeded {timeout_s:g} s"
                ) from exc
            except BaseException:
                proc.kill()
                raise
        stderr = _without_paths(stderr, workdir)

        pdf_path = workdir / "main.pdf"
        if proc.returncode != 0 or not pdf_path.is_file():
            message, line = parse_failure(stderr)
            raise CompileFailed(
                FailureKind.LATEX_ERROR, message, line=line, log_tail=stderr[-LOG_TAIL_CHARS:]
            )
        synctex = workdir / "main.synctex.gz"
        if not synctex.is_file():  # the layout map needs it; never hand back a PDF without it
            raise CompileFailed(FailureKind.LATEX_ERROR, "Tectonic wrote no SyncTeX data")
        aux = workdir / "main.aux"
        return CompileOutput(
            pdf=pdf_path.read_bytes(),
            synctex_gz=synctex.read_bytes(),
            aux=aux.read_text(encoding="utf-8", errors="replace") if aux.is_file() else "",
        )

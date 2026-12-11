"""Fill Tectonic's bundle cache (`make setup`, and the compiler image build).

Tectonic downloads resource files on first use. Doing that ahead of time keeps the first real
compile (and its timeout, docs/SECURITY.md) free of network time.

- With no arguments: one trivial document, enough for a developer machine (`make setup`).
- `--packages`: also a document that loads every package a template or hand-written LaTeX may
  load. The compiler image goes further (`shortlist.bake`, D-84).

Every document here is ours (synthetic), so Tectonic's output may be logged.
"""

import argparse
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from shortlist.compile.scan import ALLOWED_PACKAGES
from shortlist.compile.tectonic import CompileFailed, compile_tex, tectonic_command
from shortlist.config import Settings, compile_env, get_settings
from shortlist.logs import configure_logging, get_logger

WARMUP_TEX = r"""\documentclass{article}
\begin{document}
ShortListAI warm-up.
\end{document}
"""

WARMUP_TIMEOUT_S = 600  # first run downloads the bundle
# Left out of the packages document: the marks package is ours (shipped with every job,
# support.py), and fontawesome5 under XeTeX loads its icon font by system name, which the
# compiler never provides (fonts load by path only), so it can't compile anywhere (KNOWN_LIMITS).
NOT_IN_BUNDLE = frozenset({"shortlist-marks", "fontawesome5"})

log = get_logger(__name__)


def packages_tex() -> str:
    """A document that loads every package hand-written LaTeX or a template may load."""
    loads = "\n".join(
        f"\\usepackage{{{name}}}" for name in sorted(ALLOWED_PACKAGES - NOT_IN_BUNDLE)
    )
    return (
        f"\\documentclass{{article}}\n{loads}\n\\begin{{document}}\nWarm-up.\n\\end{{document}}\n"
    )


def trivial(tectonic: str, settings: Settings) -> bool:
    """Compile the fixed one-line document; False (and logged) when it fails."""
    with tempfile.TemporaryDirectory(prefix="shortlist-warmup-") as tmp:
        tmp_path = Path(tmp)
        tex = tmp_path / "warmup.tex"
        tex.write_text(WARMUP_TEX, encoding="utf-8")
        result = subprocess.run(  # noqa: S603 - fixed argv, our own document
            tectonic_command(tectonic, tex, tmp_path, only_cached=settings.tectonic_only_cached),
            capture_output=True,
            text=True,
            timeout=WARMUP_TIMEOUT_S,
            check=False,
        )
        if result.returncode != 0 or not (tmp_path / "warmup.pdf").is_file():
            log.error(
                "tectonic.warmup_failed",
                returncode=result.returncode,
                stderr_tail=result.stderr[-4000:],
            )
            return False
    return True


def packages(tectonic: str, settings: Settings) -> bool:
    """Compile `packages_tex()`; False (and logged) when it fails."""
    try:
        compile_tex(
            packages_tex(), tectonic=tectonic, timeout_s=WARMUP_TIMEOUT_S, env=compile_env(),
            only_cached=settings.tectonic_only_cached,
        )  # fmt: skip
    except CompileFailed as exc:  # our own document: safe to log
        log.error("tectonic.warmup_failed", document="packages", error=str(exc),
                  stderr_tail=exc.log_tail)  # fmt: skip
        return False
    return True


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fill Tectonic's bundle cache.")
    parser.add_argument("--packages", action="store_true", help="also every allowed package")
    args = parser.parse_args(argv)
    configure_logging()
    settings = get_settings()
    tectonic = shutil.which(settings.tectonic_bin)
    if tectonic is None:
        log.error("tectonic.not_found", tectonic_bin=settings.tectonic_bin)
        return 1
    if not trivial(tectonic, settings):
        return 1
    if args.packages and not packages(tectonic, settings):
        return 1
    log.info("tectonic.warmup_ok", only_cached=settings.tectonic_only_cached)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Pre-fetch the Tectonic bundle by compiling a trivial document (`make setup`).

Tectonic downloads its resource bundle on first use; doing it at setup time keeps the first real
compile (and its timeout, docs/SECURITY.md) free of network time.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

from shortlist.config import get_settings
from shortlist.logs import configure_logging, get_logger

WARMUP_TEX = r"""\documentclass{article}
\begin{document}
ShortListAI warm-up.
\end{document}
"""

WARMUP_TIMEOUT_S = 600  # first run downloads the bundle


def warmup_command(tectonic: str, tex_path: Path, outdir: Path) -> list[str]:
    # --untrusted even for our own file: every invocation in this codebase uses it.
    return [tectonic, "--untrusted", "--outdir", str(outdir), str(tex_path)]


def main() -> int:
    configure_logging()
    log = get_logger(__name__)
    configured = get_settings().tectonic_bin
    tectonic = shutil.which(configured)
    if tectonic is None:
        log.error("tectonic.not_found", tectonic_bin=configured)
        return 1
    with tempfile.TemporaryDirectory(prefix="shortlist-warmup-") as tmp:
        tmp_path = Path(tmp)
        tex = tmp_path / "warmup.tex"
        tex.write_text(WARMUP_TEX, encoding="utf-8")
        result = subprocess.run(  # noqa: S603 - fixed argv, our own document
            warmup_command(tectonic, tex, tmp_path),
            capture_output=True,
            text=True,
            timeout=WARMUP_TIMEOUT_S,
            check=False,
        )
        if result.returncode != 0 or not (tmp_path / "warmup.pdf").is_file():
            # Our own fixed document, so Tectonic's output contains no user content.
            log.error(
                "tectonic.warmup_failed",
                returncode=result.returncode,
                stderr_tail=result.stderr[-4000:],
            )
            return 1
    log.info("tectonic.warmup_ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

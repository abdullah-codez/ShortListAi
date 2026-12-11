"""Process hardening for the processes that run Tectonic, and the compiler image's self-check
(docs/SECURITY.md → Compile sandbox, ROADMAP M5-T1, D-84).

`--untrusted` stops shell escape but not file reads, so a document that slipped past the scan
(D-54) and the allow-list (D-55) could try to read the worker's secrets. The container gives
Tectonic nothing worth reading: a read-only root, no `.env`, a non-root user, no capabilities.
What's left is the worker's own environment (DATABASE_URL, the storage key), which Tectonic,
running as the same user, could read from `/proc/<worker pid>/environ`. `harden()` marks the
worker non-dumpable, which makes the kernel hand its `/proc` files to root, so that read fails.

`python -m shortlist.compile.sandbox` checks all of this from inside a running container, and
compiles one document with the baked-in bundle. CI runs it against the built image under the
same flags as `infra/docker-compose.yml` with the network switched off.
"""

import ctypes
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from shortlist.config import COMPILE_ENV_PASSTHROUGH, compile_env, get_settings
from shortlist.logs import configure_logging, get_logger

PR_SET_DUMPABLE = 4  # <linux/prctl.h>
PR_GET_DUMPABLE = 3

log = get_logger(__name__)


def harden() -> bool:
    """Make this process non-dumpable (Linux only), so child processes running as the same user
    can't read its memory or `/proc/<pid>/environ`. Children start dumpable again after exec, so
    this protects the worker from Tectonic, not the other way round. True when applied."""
    if sys.platform != "linux":
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_DUMPABLE) failed")
    return bool(libc.prctl(PR_GET_DUMPABLE, 0, 0, 0, 0) == 0)


# A child (as Tectonic would be) trying to read its parent's environment. Exit 0 = it could.
_PEEK = "import os,sys; open(f'/proc/{os.getppid()}/environ','rb').read(); sys.exit(0)"


def parent_environ_readable() -> bool:
    """Whether a child started with the compile environment can read this process's environ."""
    proc = subprocess.run(  # noqa: S603 - fixed argv
        [sys.executable, "-c", _PEEK], env=compile_env(), capture_output=True, check=False
    )
    return proc.returncode == 0


def root_is_read_only() -> bool:
    if sys.platform == "win32":
        return False
    return bool(os.statvfs("/").f_flag & os.ST_RDONLY)


def tmp_is_writable() -> bool:
    try:
        with tempfile.NamedTemporaryFile(prefix="shortlist-check-") as f:
            f.write(b"x")
    except OSError:
        return False
    return True


def check() -> list[str]:
    """Problems with the sandbox this process runs in; empty when it's sound. Linux only."""
    problems: list[str] = []
    settings = get_settings()
    if sys.platform != "linux":
        return ["the sandbox check runs only on Linux (inside the compiler image)"]
    if os.geteuid() == 0:
        problems.append("running as root")
    if not root_is_read_only():
        problems.append("the root filesystem is writable")
    if not tmp_is_writable():
        problems.append("the temp directory isn't writable")
    if Path("/proc/self/status").read_text().find("CapEff:\t0000000000000000") < 0:
        problems.append("the process has capabilities")
    if not settings.tectonic_only_cached:
        problems.append("TECTONIC_ONLY_CACHED is off")
    leaked = set(compile_env()) - set(COMPILE_ENV_PASSTHROUGH) - {"TECTONIC_UNTRUSTED_MODE"}
    if leaked:
        problems.append(f"the compile environment passes {sorted(leaked)}")
    if not harden():
        problems.append("couldn't make the worker non-dumpable")
    if parent_environ_readable():
        problems.append("a compile can read the worker's environment")
    # Imported late: the warm-up pulls in the adapters, which the checks above don't need.
    from shortlist.compile.tectonic import CompileFailed, compile_tex
    from shortlist.compile.warmup import WARMUP_TEX, packages_tex

    for name, tex in (("trivial", WARMUP_TEX), ("packages", packages_tex())):
        try:
            compile_tex(
                tex, tectonic=settings.tectonic_bin, timeout_s=settings.compile_timeout_s * 3,
                env=compile_env(), only_cached=True,
            )  # fmt: skip
        except CompileFailed as exc:  # our own documents: safe to report
            problems.append(f"the {name} document didn't compile offline: {exc}")
    return problems


def main() -> int:
    configure_logging()
    problems = check()
    for problem in problems:
        log.error("sandbox.problem", problem=problem)
    if problems:
        return 1
    log.info("sandbox.ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

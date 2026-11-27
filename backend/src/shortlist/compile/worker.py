"""Compile worker entry point (docs/ARCHITECTURE.md, docs/SECURITY.md).

The `jobs(kind=compile)` loop arrives with M1-T4. Until then this starts, reports that it has
nothing to run, and exits 0.
"""

from shortlist.logs import configure_logging, get_logger

HANDLED_KINDS: tuple[str, ...] = ()


def main() -> int:
    configure_logging()
    get_logger(__name__).info(
        "compile_worker.no_handlers", kinds=list(HANDLED_KINDS), next_task="M1-T4"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

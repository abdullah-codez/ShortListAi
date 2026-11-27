"""Job worker entry point: runs the ingest and tailor graphs (docs/ARCHITECTURE.md).

No job kinds are implemented yet. The job loop arrives with M1-T10 (ingest, replica only)
and M3-T6 (tailor). Until then this starts, reports that it has nothing to run, and exits 0.
"""

from shortlist.logs import configure_logging, get_logger

HANDLED_KINDS: tuple[str, ...] = ()


def main() -> int:
    configure_logging()
    get_logger(__name__).info("worker.no_handlers", kinds=list(HANDLED_KINDS), next_task="M1-T10")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Tailoring eval runner (`make eval-tailor`, docs/TESTING.md).

Not implemented until M3-T11. It validates the cases (`evals.corpus`), says plainly that no
metrics were computed, and exits 0 so the Makefile contract holds. It never prints document text.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from evals.corpus import CorpusError, load_cases


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tailoring eval.")
    parser.add_argument("--cases", type=Path, required=True)
    args = parser.parse_args(argv)
    if not args.cases.is_dir():
        print(f"eval-tailor: cases directory not found: {args.cases}")
        return 2
    try:
        load_cases(args.cases.resolve())
    except CorpusError as exc:
        for problem in exc.problems:
            print(f"eval-tailor: invalid corpus: {problem}")
        return 1
    print("eval-tailor: NOT IMPLEMENTED (M3-T11). No metrics computed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

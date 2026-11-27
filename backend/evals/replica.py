"""Replica eval runner (`make eval-replica`, docs/TESTING.md).

Not implemented until M2-T9. It validates the manifest (`evals.corpus`), says plainly that no
metrics were computed, and exits 0 so the Makefile contract holds. It never prints document text.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from evals.corpus import CorpusError, load_manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replica fidelity eval.")
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args(argv)
    if not args.manifest.is_file():
        print(f"eval-replica: manifest not found: {args.manifest}")
        return 2
    try:
        load_manifest(args.manifest.resolve())
    except CorpusError as exc:
        for problem in exc.problems:
            print(f"eval-replica: invalid corpus: {problem}")
        return 1
    print("eval-replica: NOT IMPLEMENTED (M2-T9). No metrics computed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

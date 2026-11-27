"""Synthetic replica corpus generator (docs/TESTING.md → Replica manifest). Skeleton for M0-T4.

M1-T9 fills in `generate`: render random content trees with each adapter under randomised
style specs, and write each PDF with its exact ground truth (tree + style). What's fixed now is
the output contract, so the manifest, validators and eval runner can rely on it:

- files go to `corpus/replica/synthetic/<id>.pdf`, `<id>.tree.json` and `<id>.style.json`;
- ids are `synth-<adapter>-<seed>-<index>`, so the same seed always gives the same files;
- every file gets a manifest item with `origin: synthetic`.

Synthetic files are never labelled as real (`origin: consented` is only for the user's files).
"""

import argparse
import random
from collections.abc import Sequence
from typing import Literal

from evals.corpus import ReplicaItem

Adapter = Literal["jakes", "generic"]
SYNTH_DIR = "replica/synthetic"  # relative to corpus/
_TIER: dict[Adapter, Literal["A", "B"]] = {"jakes": "A", "generic": "B"}


def item_id(adapter: Adapter, seed: int, index: int) -> str:
    return f"synth-{adapter}-{seed}-{index:04d}"


def item_rng(seed: int, index: int) -> random.Random:
    """A per-item generator: item i is the same however many items are generated."""
    return random.Random(f"{seed}:{index}")  # noqa: S311 - test data, not security


def manifest_item(adapter: Adapter, seed: int, index: int, *, pages: int) -> ReplicaItem:
    ident = item_id(adapter, seed, index)
    return ReplicaItem(
        id=ident,
        path=f"{SYNTH_DIR}/{ident}.pdf",
        origin="synthetic",
        source_kind="latex",
        expected_tier=_TIER[adapter],
        expected_adapter=adapter,
        pages=pages,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic replica corpus items.")
    parser.add_argument("--adapter", choices=sorted(_TIER), default="jakes")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.parse_args(argv)
    print("eval-synth: NOT IMPLEMENTED (M1-T9). No files written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

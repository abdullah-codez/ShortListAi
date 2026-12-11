"""compile/sandbox.py and the image's bake list (M5-T1, D-84)."""

import subprocess
import sys
from pathlib import Path

import pytest

from shortlist.adapters.generic.presets import presets
from shortlist.bake import documents
from shortlist.compile import sandbox
from shortlist.compile.scan import ALLOWED_PACKAGES
from shortlist.compile.warmup import NOT_IN_BUNDLE, packages_tex
from tests.paths import REPO_ROOT

SYNTHETIC = REPO_ROOT / "corpus" / "replica" / "synthetic"

# Run in a child so the test process itself stays dumpable.
_HARDEN_THEN_PEEK = """
from shortlist.compile.sandbox import harden, parent_environ_readable
before = parent_environ_readable()
applied = harden()
after = parent_environ_readable()
print(before, applied, after)
"""


@pytest.mark.skipif(sys.platform != "linux", reason="prctl and /proc are Linux-only")
def test_harden_hides_the_workers_environment_from_its_children() -> None:
    out = subprocess.run(
        [sys.executable, "-c", _HARDEN_THEN_PEEK], capture_output=True, text=True, check=True
    ).stdout.split()
    assert out == ["True", "True", "False"]


@pytest.mark.skipif(sys.platform == "linux", reason="the no-op path")
def test_harden_is_a_no_op_off_linux() -> None:
    assert sandbox.harden() is False
    assert sandbox.check() == ["the sandbox check runs only on Linux (inside the compiler image)"]


def test_the_packages_document_loads_every_allowed_package_from_the_bundle() -> None:
    tex = packages_tex()
    for name in ALLOWED_PACKAGES - NOT_IN_BUNDLE:
        assert f"\\usepackage{{{name}}}" in tex
    for name in NOT_IN_BUNDLE:
        assert f"\\usepackage{{{name}}}" not in tex


def test_bake_covers_every_synthetic_pair_and_every_generic_preset() -> None:
    names = [name for name, _, _ in documents(SYNTHETIC)]
    pairs = sorted(p.name.removesuffix(".tree.json") for p in SYNTHETIC.glob("*.tree.json"))
    assert names[: len(pairs)] == pairs
    assert names[len(pairs) :] == [f"preset:{p}" for p in sorted(presets())]
    families = {
        ref.family
        for _, _, style in documents(SYNTHETIC)
        for ref in (style.fonts.body, style.fonts.heading, style.fonts.name)
    }
    assert len(families) >= 8  # every bundled family reaches the cache


def test_bake_refuses_an_empty_directory(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"no \*\.tree\.json"):
        list(documents(tmp_path))

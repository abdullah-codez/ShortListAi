"""Bundled fonts (M1-T2): every file exists, matches its sha256, has a permitted licence."""

import re
import shutil
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from shortlist.docmodel.fonts import (
    CATALOGUE,
    FONTS_DIR,
    PERMITTED_LICENCES,
    STYLES,
    FontCatalogue,
    FontProblem,
    catalogue,
    load_catalogue,
    verify,
)

# ROADMAP.md M1-T2: the initial set.
REQUIRED = {
    "latin-modern-roman", "xcharter", "carlito", "caladea", "liberation-sans", "liberation-serif",
    "liberation-mono", "lato", "source-sans-3",
}  # fmt: skip
FONT_MAGIC = (b"OTTO", b"\x00\x01\x00\x00")


def test_bundled_catalogue_is_complete_and_verified() -> None:
    cat = catalogue()
    assert {f.id for f in cat.families} >= REQUIRED
    for family in cat.families:
        assert family.licence in PERMITTED_LICENCES
        for style in STYLES:
            assert family.path(style).read_bytes()[:4] in FONT_MAGIC, (family.id, style)


def test_spec_metric_mappings_are_recorded() -> None:
    cat = catalogue()
    assert "Calibri*" in cat.get("carlito").metric_compatible_with
    assert "Cambria*" in cat.get("caladea").metric_compatible_with
    assert "Arial*" in cat.get("liberation-sans").metric_compatible_with
    assert "CMR*" in cat.get("latin-modern-roman").exact
    with pytest.raises(KeyError):
        cat.get("comic-sans")


@pytest.fixture
def copied(tmp_path: Path) -> tuple[Path, dict[str, object]]:
    root = tmp_path / "fonts"
    shutil.copytree(FONTS_DIR, root)
    return root, yaml.safe_load(CATALOGUE.read_text(encoding="utf-8"))


def _load(data: dict[str, object]) -> FontCatalogue:
    return FontCatalogue.model_validate(data)


def test_an_altered_font_file_is_detected(copied: tuple[Path, dict[str, object]]) -> None:
    root, data = copied
    target = root / "lato" / "Lato-Regular.ttf"
    target.write_bytes(target.read_bytes() + b"x")
    with pytest.raises(FontProblem, match=re.escape("Lato-Regular.ttf doesn't match its sha256")):
        verify(_load(data), root)


def test_a_missing_file_or_licence_is_detected(copied: tuple[Path, dict[str, object]]) -> None:
    root, data = copied
    (root / "carlito" / "Carlito-Bold.ttf").unlink()
    (root / "xcharter" / "LICENSE.txt").unlink()
    with pytest.raises(FontProblem) as excinfo:
        verify(_load(data), root)
    assert "missing carlito/Carlito-Bold.ttf" in str(excinfo.value)
    assert "xcharter: licence file missing" in str(excinfo.value)


def test_a_mislabelled_licence_is_detected(copied: tuple[Path, dict[str, object]]) -> None:
    root, data = copied
    families = data["families"]
    assert isinstance(families, list)
    families[0]["licence"] = "OFL-1.1"  # latin-modern-roman's file is the GUST licence
    with pytest.raises(FontProblem, match=re.escape("doesn't read as OFL-1.1")):
        verify(_load(data), root)


@pytest.mark.parametrize(
    "change",
    [
        {"licence": "GPL-3.0"},  # not permitted
        {"files": {"regular": {"path": "lato/Lato-Regular.ttf", "sha256": "0" * 64}}},  # styles
        {"licence_file": "other/LICENSE.txt"},  # outside the family folder
        {"class": "script"},
    ],
)
def test_catalogue_entries_are_validated(change: dict[str, object]) -> None:
    data = yaml.safe_load(CATALOGUE.read_text(encoding="utf-8"))
    data["families"][0].update(change)
    with pytest.raises(ValidationError):
        _load(data)


def test_duplicate_ids_are_rejected() -> None:
    data = yaml.safe_load(CATALOGUE.read_text(encoding="utf-8"))
    data["families"].append(data["families"][0])
    with pytest.raises(ValidationError):
        _load(data)


def test_load_catalogue_reads_the_committed_file() -> None:
    assert load_catalogue() == catalogue()

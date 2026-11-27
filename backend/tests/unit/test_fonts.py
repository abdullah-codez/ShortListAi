"""Bundled fonts (M1-T2): files, licences, checksums, schema and name matching (D-51, D-52)."""

import copy
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from shortlist.adapters.fontspec import font_declaration
from shortlist.docmodel.fonts import (
    CATALOGUE,
    FONTS_DIR,
    PERMITTED_LICENCES,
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


def _data() -> dict[str, Any]:
    data = yaml.safe_load(CATALOGUE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_bundled_catalogue_is_complete_and_verified() -> None:
    cat = catalogue()
    assert {f.id for f in cat.families} >= REQUIRED
    for family in cat.families:
        assert family.licence in PERMITTED_LICENCES
        for role, file in family.all_files():
            assert (FONTS_DIR / file.path).read_bytes()[:4] in FONT_MAGIC, (family.id, role)


def test_latin_modern_has_small_caps_and_optical_sizes() -> None:
    lm = catalogue().get("latin-modern-roman")
    assert set(lm.smallcaps) == {"regular", "italic"}
    assert [s.from_pt for s in lm.optical["regular"]] == [0, 11, 15]
    assert lm.notice_file is not None


@pytest.mark.parametrize(
    ("pdf_font", "family", "kind"),
    [
        ("ABCDEF+CMR10", "latin-modern-roman", "exact"),
        ("CMCSC10", "latin-modern-roman", "exact"),
        ("LMRomanCaps10-Regular", "latin-modern-roman", "exact"),
        ("XCharter-Bold", "xcharter", "exact"),
        ("Calibri,Bold", "carlito", "metric"),
        ("Cambria", "caladea", "metric"),
        ("Arial-BoldMT", "liberation-sans", "metric"),
        ("ArialMT", "liberation-sans", "metric"),
        ("TimesNewRomanPS-BoldMT", "liberation-serif", "metric"),
        ("TeXGyreTermes-Regular", "liberation-serif", "metric"),
        ("CourierNewPSMT", "liberation-mono", "metric"),
        ("SourceSansPro-Regular", "source-sans-3", "metric"),
        ("Lato-Bold", "lato", "exact"),
    ],
)
def test_pdf_fonts_map_to_families(pdf_font: str, family: str, kind: str) -> None:
    match = catalogue().match(pdf_font)
    assert match is not None
    assert (match[0].id, match[1]) == (family, kind)


@pytest.mark.parametrize("pdf_font", ["ArialNarrow", "HelveticaNeue-Bold", "CambriaMath", "Comic"])
def test_lookalikes_are_not_claimed_as_matches(pdf_font: str) -> None:
    assert catalogue().match(pdf_font) is None  # -> "closest", flagged to the user


@pytest.mark.parametrize("pdf_font", ["CMSY10", "CMMI10", "ABCDEF+MSAM10", "SymbolMT"])
def test_math_and_symbol_fonts_are_ignored(pdf_font: str) -> None:
    assert catalogue().ignored(pdf_font)
    assert catalogue().match(pdf_font) is None


def test_fontspec_declaration_uses_job_paths_sizes_and_caps() -> None:
    line = font_declaration(catalogue().get("latin-modern-roman"))
    assert line.startswith(r"\setmainfont{lmroman10-regular.otf}[Path=./fonts/latin-modern-roman/,")
    assert "SmallCapsFont=lmromancaps10-regular.otf" in line
    assert "{Size=11-15,Font=lmroman12-regular.otf}" in line
    assert "{Size=15-,Font=lmroman17-regular.otf}" in line
    assert "Size=-11" in line
    assert "SizeFeatures" not in font_declaration(catalogue().get("lato"))


@pytest.fixture
def copied(tmp_path: Path) -> Path:
    root = tmp_path / "fonts"
    shutil.copytree(FONTS_DIR, root)
    return root


def test_an_altered_font_file_is_detected(copied: Path) -> None:
    target = copied / "lato" / "Lato-Regular.ttf"
    target.write_bytes(target.read_bytes() + b"x")
    with pytest.raises(FontProblem, match=re.escape("Lato-Regular.ttf doesn't match its sha256")):
        verify(FontCatalogue.model_validate(_data()), copied)


def test_missing_files_licences_and_notices_are_detected(copied: Path) -> None:
    (copied / "carlito" / "Carlito-Bold.ttf").unlink()
    (copied / "xcharter" / "LICENSE.txt").unlink()
    (copied / "latin-modern-roman" / "NOTICE.txt").unlink()
    with pytest.raises(FontProblem) as excinfo:
        verify(FontCatalogue.model_validate(_data()), copied)
    text = str(excinfo.value)
    assert "missing carlito/Carlito-Bold.ttf" in text
    assert "xcharter: licence file missing" in text
    assert "latin-modern-roman: notice file missing" in text


def test_an_unlisted_font_file_is_detected(copied: Path) -> None:
    (copied / "lato" / "Lato-Black.ttf").write_bytes(b"OTTO")
    with pytest.raises(
        FontProblem, match=re.escape("files not in fonts.yaml: ['lato/Lato-Black.ttf']")
    ):
        verify(FontCatalogue.model_validate(_data()), copied)


def test_a_mislabelled_licence_is_detected(copied: Path) -> None:
    data = _data()
    data["families"][0]["licence"] = "OFL-1.1"  # latin-modern-roman's file is the GUST licence
    with pytest.raises(FontProblem, match=re.escape("doesn't read as OFL-1.1")):
        verify(FontCatalogue.model_validate(data), copied)


@pytest.mark.parametrize(
    "change",
    [
        {"licence": "GPL-3.0"},  # not permitted
        {"files": {"regular": {"path": "lato/Lato-Regular.ttf", "sha256": "0" * 64}}},  # styles
        {"licence_file": "other/LICENSE.txt"},  # outside the family folder
        {"licence_file": "latin-modern-roman/.hidden"},  # leading dot
        {"class": "script"},
        {"optical": {"regular": [{"from_pt": 5, "file": {"path": "latin-modern-roman/x.otf",
                                                          "sha256": "0" * 64}}]}},  # not from 0
    ],
)  # fmt: skip
def test_catalogue_entries_are_validated(change: dict[str, Any]) -> None:
    data = _data()
    data["families"][0].update(change)
    with pytest.raises(ValidationError):
        FontCatalogue.model_validate(data)


def test_duplicate_ids_are_rejected() -> None:
    data = _data()
    data["families"].append(copy.deepcopy(data["families"][0]))
    with pytest.raises(ValidationError):
        FontCatalogue.model_validate(data)


def test_cached_catalogue_is_immutable() -> None:
    cat = catalogue()
    assert isinstance(cat.families, tuple)
    assert isinstance(cat.families[0].exact, tuple)


def test_load_catalogue_reads_the_committed_file() -> None:
    assert load_catalogue() == catalogue()

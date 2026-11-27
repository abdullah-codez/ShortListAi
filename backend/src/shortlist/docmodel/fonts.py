"""The bundled font catalogue: `backend/fonts/fonts.yaml` (docs/REPLICA_ENGINE.md section 5).

`FontRef.family` is an id from this catalogue. Adapters load fonts only through these paths
(fontspec with explicit files, never a system lookup), and the replica engine maps PDF font
names to families with `exact` and `metric_compatible_with`. Permitted licences: D-51.
"""

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# backend/fonts. M5-T3 replaces __file__-derived paths for deployment.
FONTS_DIR = Path(__file__).resolve().parents[3] / "fonts"
CATALOGUE = FONTS_DIR / "fonts.yaml"

# D-51: OFL and Apache, plus the two free TeX font licences used unmodified.
Licence = Literal["OFL-1.1", "Apache-2.0", "GUST-Font-License", "Bitstream-Charter"]
PERMITTED_LICENCES: frozenset[str] = frozenset(
    {"OFL-1.1", "Apache-2.0", "GUST-Font-License", "Bitstream-Charter"}
)
# Text each licence file must contain, so a mislabelled licence fails the check.
LICENCE_MARKERS: dict[str, str] = {
    "OFL-1.1": "SIL Open Font License",
    "Apache-2.0": "Apache License",
    "GUST-Font-License": "GUST Font License",
    "Bitstream-Charter": "Bitstream",
}
Style = Literal["regular", "bold", "italic", "bolditalic"]
STYLES: tuple[Style, ...] = ("regular", "bold", "italic", "bolditalic")
_MODEL = ConfigDict(extra="forbid", frozen=True)
RelPath = Annotated[str, StringConstraints(pattern=r"^[a-z0-9\-]+/[A-Za-z0-9.\-_]+$")]


class FontFile(BaseModel):
    model_config = _MODEL

    path: RelPath
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class FontFamily(BaseModel):
    model_config = _MODEL

    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9\-]*$")]
    name: str
    class_: Literal["serif", "sans", "mono"] = Field(alias="class")
    licence: Licence
    licence_file: RelPath
    version: str
    source: str
    exact: list[str]
    metric_compatible_with: list[str]
    files: dict[Style, FontFile]

    @model_validator(mode="after")
    def _complete(self) -> "FontFamily":
        if set(self.files) != set(STYLES):
            raise ValueError(f"{self.id}: needs exactly {list(STYLES)}")
        for ref in (self.licence_file, *(f.path for f in self.files.values())):
            if not ref.startswith(f"{self.id}/"):
                raise ValueError(f"{self.id}: {ref} must live in {self.id}/")
        return self

    def path(self, style: Style, root: Path = FONTS_DIR) -> Path:
        return root / self.files[style].path


class FontCatalogue(BaseModel):
    model_config = _MODEL

    families: list[FontFamily]

    @model_validator(mode="after")
    def _unique(self) -> "FontCatalogue":
        ids = [f.id for f in self.families]
        if len(ids) != len(set(ids)):
            raise ValueError("font family ids must be unique")
        return self

    def get(self, family_id: str) -> FontFamily:
        for family in self.families:
            if family.id == family_id:
                return family
        raise KeyError(f"unknown font family {family_id!r}")


class FontProblem(ValueError):
    """A bundled font file is missing, altered or carries the wrong licence."""


def load_catalogue(path: Path = CATALOGUE) -> FontCatalogue:
    with path.open(encoding="utf-8") as fh:
        return FontCatalogue.model_validate(yaml.safe_load(fh))


def verify(catalogue: FontCatalogue, root: Path = FONTS_DIR) -> None:
    """Check every file exists with its recorded sha256 and every licence file matches."""
    problems = []
    for family in catalogue.families:
        licence = root / family.licence_file
        if not licence.is_file():
            problems.append(f"{family.id}: licence file missing")
        elif LICENCE_MARKERS[family.licence] not in licence.read_text(
            encoding="utf-8", errors="replace"
        ):
            problems.append(f"{family.id}: licence file doesn't read as {family.licence}")
        for style, file in family.files.items():
            target = root / file.path
            if not target.is_file():
                problems.append(f"{family.id} {style}: missing {file.path}")
            elif hashlib.sha256(target.read_bytes()).hexdigest() != file.sha256:
                problems.append(f"{family.id} {style}: {file.path} doesn't match its sha256")
    if problems:
        raise FontProblem("; ".join(problems))


@lru_cache(maxsize=1)
def catalogue() -> FontCatalogue:
    """The bundled catalogue, verified once per process."""
    loaded = load_catalogue()
    verify(loaded)
    return loaded

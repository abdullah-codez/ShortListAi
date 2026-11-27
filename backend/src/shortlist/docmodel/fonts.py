"""The bundled font catalogue: `backend/fonts/fonts.yaml` (docs/REPLICA_ENGINE.md section 5).

`FontRef.family` is an id from this catalogue. Adapters load fonts only through these files,
copied into the compile job as `assets()` and loaded by relative path through fontspec (never by
system lookup). The replica engine maps PDF font names to families with `match()`.
Licences: D-51. Faces, optical sizes and name matching: D-52.
"""

import fnmatch
import hashlib
import re
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# backend/fonts. M5-T3 replaces __file__-derived paths for deployment.
FONTS_DIR = Path(__file__).resolve().parents[3] / "fonts"
CATALOGUE = FONTS_DIR / "fonts.yaml"
ASSET_DIR = "fonts"  # job-directory folder fonts are copied into (DOCUMENT_MODEL.md §5)

# D-51: OFL and Apache, plus the two free TeX font licences used unmodified.
Licence = Literal["OFL-1.1", "Apache-2.0", "GUST-Font-License", "Bitstream-Charter"]
PERMITTED_LICENCES: frozenset[str] = frozenset(
    {"OFL-1.1", "Apache-2.0", "GUST-Font-License", "Bitstream-Charter"}
)
# Text each licence file must contain, so a mislabelled licence fails the check.
LICENCE_MARKERS: dict[str, str] = {
    "OFL-1.1": "SIL OPEN FONT LICENSE Version 1.1",
    "Apache-2.0": "Apache License, Version 2.0",
    "GUST-Font-License": "GUST Font License",
    "Bitstream-Charter": "BITSTREAM CHARTER is a registered trademark",
}
Style = Literal["regular", "bold", "italic", "bolditalic"]
STYLES: tuple[Style, ...] = ("regular", "bold", "italic", "bolditalic")
CapsStyle = Literal["regular", "italic"]
MatchKind = Literal["exact", "metric"]
_MODEL = ConfigDict(extra="forbid", frozen=True)
# "<family id>/<file>", no leading dots anywhere.
RelPath = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9\-]*/[A-Za-z0-9][A-Za-z0-9.\-_]*$")
]
_SUBSET_TAG = re.compile(r"^[A-Z]{6}\+")
_STYLE_SUFFIX = re.compile(r"[-,].*$")


class FontFile(BaseModel):
    model_config = _MODEL

    path: RelPath
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class OpticalSize(BaseModel):
    """A design used from `from_pt` upward (until the next entry's `from_pt`)."""

    model_config = _MODEL

    from_pt: Annotated[float, Field(ge=0, le=100)]
    file: FontFile


class FontFamily(BaseModel):
    model_config = _MODEL

    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9\-]*$")]
    name: str
    class_: Literal["serif", "sans", "mono"] = Field(alias="class")
    licence: Licence
    licence_file: RelPath
    notice_file: RelPath | None = None  # e.g. LPPL clause 6 notice for a partial bundle
    package_version: str  # the upstream package or release the files came from
    source: str
    exact: tuple[str, ...]
    metric_compatible_with: tuple[str, ...]
    files: dict[Style, FontFile]
    smallcaps: dict[CapsStyle, FontFile] = {}
    smcp_styles: tuple[Style, ...] = ()  # styles whose font file has an OpenType smcp feature
    optical: dict[Style, tuple[OpticalSize, ...]] = {}

    @model_validator(mode="after")
    def _complete(self) -> "FontFamily":
        if set(self.files) != set(STYLES):
            raise ValueError(f"{self.id}: needs exactly {list(STYLES)}")
        refs = [self.licence_file, *(f.path for _, f in self.all_files())]
        if self.notice_file:
            refs.append(self.notice_file)
        for ref in refs:
            if not ref.startswith(f"{self.id}/"):
                raise ValueError(f"{self.id}: {ref} must live in {self.id}/")
        for style, sizes in self.optical.items():
            starts = [s.from_pt for s in sizes]
            if not sizes or starts[0] != 0 or starts != sorted(set(starts)):
                raise ValueError(f"{self.id} {style}: optical sizes must start at 0 and ascend")
            if self.files[style] not in [s.file for s in sizes]:
                raise ValueError(f"{self.id} {style}: the main file must be one of its sizes")
        return self

    def all_files(self) -> Iterator[tuple[str, FontFile]]:
        """(role, file) for every font file, main faces first."""
        seen: set[str] = set()
        roles: list[tuple[str, FontFile]] = [(s, self.files[s]) for s in STYLES]
        roles += [(f"smallcaps-{s}", f) for s, f in self.smallcaps.items()]
        roles += [
            (f"{s}@{o.from_pt:g}", o.file) for s, sizes in self.optical.items() for o in sizes
        ]
        for role, file in roles:
            if file.path not in seen:
                seen.add(file.path)
                yield role, file

    def has_smallcaps(self, series: str) -> bool:
        """Whether `\\scshape` gives real small caps in this series ("regular" or "bold")."""
        style: Style = "bold" if series == "bold" else "regular"
        face = "regular" if style == "regular" else None
        return (face is not None and face in self.smallcaps) or style in self.smcp_styles

    def path(self, style: Style, root: Path = FONTS_DIR) -> Path:
        return root / self.files[style].path

    def assets(self, root: Path = FONTS_DIR) -> dict[str, Path]:
        """Job-directory name -> source file, for `compile_tex(assets=...)`."""
        return {f"{ASSET_DIR}/{f.path}": root / f.path for _, f in self.all_files()}


def _base_name(pdf_font: str) -> str:
    """`ABCDEF+Arial-BoldMT` -> `Arial`: no subset tag, nothing from the first `-` or `,`."""
    return _STYLE_SUFFIX.sub("", _SUBSET_TAG.sub("", pdf_font.strip()))


class FontCatalogue(BaseModel):
    model_config = _MODEL

    families: tuple[FontFamily, ...]
    ignore: tuple[str, ...] = ()  # math and symbol fonts: never mapped, never flagged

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

    def ignored(self, pdf_font: str) -> bool:
        base = _base_name(pdf_font)
        return any(fnmatch.fnmatchcase(base, p) for p in self.ignore)

    def match(self, pdf_font: str) -> tuple[FontFamily, MatchKind] | None:
        """Map a PDF font name to a bundled family (D-52).

        Patterns are case-sensitive globs matched against the base name (see `_base_name`).
        `exact` wins over `metric`; within a kind, the first family in the file wins. None means
        no mapping (the replica engine then picks `closest` and tells the user) or an ignored
        font. Weight and width variants (Light, Narrow) are handled by the replica engine.
        """
        if self.ignored(pdf_font):
            return None
        base = _base_name(pdf_font)
        for kind in ("exact", "metric"):
            for family in self.families:
                patterns = family.exact if kind == "exact" else family.metric_compatible_with
                if any(fnmatch.fnmatchcase(base, p) for p in patterns):
                    return family, "exact" if kind == "exact" else "metric"
        return None


class FontProblem(ValueError):
    """A bundled font file is missing, altered, unlisted or carries the wrong licence."""


def load_catalogue(path: Path = CATALOGUE) -> FontCatalogue:
    with path.open(encoding="utf-8") as fh:
        return FontCatalogue.model_validate(yaml.safe_load(fh))


def listed_paths(catalogue: FontCatalogue) -> set[str]:
    """Every file the catalogue accounts for, relative to the fonts directory."""
    listed = {"fonts.yaml"}
    for family in catalogue.families:
        listed.add(family.licence_file)
        if family.notice_file:
            listed.add(family.notice_file)
        listed.update(f.path for _, f in family.all_files())
    return listed


def verify(catalogue: FontCatalogue, root: Path = FONTS_DIR) -> None:
    """Every file exists with its sha256, every licence reads right, and nothing is unlisted."""
    problems = []
    for family in catalogue.families:
        licence = root / family.licence_file
        if not licence.is_file():
            problems.append(f"{family.id}: licence file missing")
        elif LICENCE_MARKERS[family.licence] not in licence.read_text(
            encoding="utf-8", errors="replace"
        ):
            problems.append(f"{family.id}: licence file doesn't read as {family.licence}")
        if family.notice_file and not (root / family.notice_file).is_file():
            problems.append(f"{family.id}: notice file missing")
        for role, file in family.all_files():
            target = root / file.path
            if not target.is_file():
                problems.append(f"{family.id} {role}: missing {file.path}")
            elif hashlib.sha256(target.read_bytes()).hexdigest() != file.sha256:
                problems.append(f"{family.id} {role}: {file.path} doesn't match its sha256")
    present = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    unlisted = sorted(present - listed_paths(catalogue))
    if unlisted:
        problems.append(f"files not in fonts.yaml: {unlisted}")
    if problems:
        raise FontProblem("; ".join(problems))


@lru_cache(maxsize=1)
def catalogue() -> FontCatalogue:
    """The bundled catalogue, verified once per process."""
    loaded = load_catalogue()
    verify(loaded)
    return loaded

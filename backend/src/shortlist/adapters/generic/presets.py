"""The generic adapter's style presets (`presets/*.yaml`), offered by the template picker."""

from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from shortlist.docmodel.models import StyleSpec

PRESET_DIR = Path(__file__).parent / "presets"


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    title: str
    style: StyleSpec


@cache
def presets() -> dict[str, Preset]:
    """Every preset by id, in file-name order. A broken preset file fails loudly."""
    out: dict[str, Preset] = {}
    for path in sorted(PRESET_DIR.glob("*.yaml")):
        preset = Preset.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if preset.id != path.stem:
            raise ValueError(f"{path.name}: id {preset.id!r} must match the file name")
        out[preset.id] = preset
    return out


def preset_style(preset_id: str) -> StyleSpec:
    return presets()[preset_id].style

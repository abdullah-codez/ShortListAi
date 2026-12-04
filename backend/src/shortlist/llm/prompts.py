"""Prompt files (docs/LLM.md → Prompts): `backend/prompts/<name>.v<N>.md` with front matter.

`load_prompt` takes the pinned version from `pins.yaml`, else the highest. A change always adds
a new version file; old ones stay. Inputs are appended after the static text as labelled blocks,
so the part providers cache comes first.
"""

import re
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from shortlist.llm.port import PromptRef, Role

PROMPT_DIR = Path(__file__).resolve().parents[3] / "prompts"
PINS_FILE = Path(__file__).with_name("pins.yaml")
_FILE = re.compile(r"^(?P<name>[a-z_]+)\.v(?P<version>\d+)\.md$")
_FRONT = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)


class PromptError(ValueError):
    """A prompt file is missing or malformed. A deploy bug, never a user error."""


class Prompt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    version: int
    role: Role
    schema_name: str
    inputs: list[str]
    thinking: bool = False
    max_output_tokens: int
    text: str

    def render(self, values: dict[str, str] | None = None) -> str:
        """The user message: each declared input as a `[name]` block, in the declared order."""
        values = dict(values or {})
        if set(values) != set(self.inputs):
            raise PromptError(
                f"{self.name}: inputs {sorted(values)} don't match the declared {self.inputs}"
            )
        return "\n\n".join(f"[{name}]\n{values[name].rstrip()}" for name in self.inputs)


@cache
def _pins() -> dict[str, int]:
    if not PINS_FILE.is_file():
        return {}
    data = yaml.safe_load(PINS_FILE.read_text(encoding="utf-8")) or {}
    return {str(k): int(v) for k, v in data.items()}


def _versions(name: str, directory: Path) -> dict[int, Path]:
    out: dict[int, Path] = {}
    for path in directory.glob(f"{name}.v*.md"):
        m = _FILE.match(path.name)
        if m and m.group("name") == name:
            out[int(m.group("version"))] = path
    return out


def load_prompt(ref: PromptRef, directory: Path = PROMPT_DIR) -> Prompt:
    found = _versions(ref.name, directory)
    if not found:
        raise PromptError(f"no prompt file for {ref.name!r}")
    version = ref.version if ref.version is not None else _pins().get(ref.name, max(found))
    if version not in found:
        raise PromptError(f"{ref.name} has no version {version}")
    raw = found[version].read_text(encoding="utf-8").replace("\r\n", "\n")
    m = _FRONT.match(raw)
    if not m:
        raise PromptError(f"{found[version].name}: no front matter")
    meta = yaml.safe_load(m.group("meta")) or {}
    if meta.get("name") != ref.name or int(meta.get("version", -1)) != version:
        raise PromptError(f"{found[version].name}: front matter name or version doesn't match")
    return Prompt(
        name=ref.name,
        version=version,
        role=meta["role"],
        schema_name=meta["schema"],
        inputs=list(meta["inputs"]),
        thinking=bool(meta.get("thinking", False)),
        max_output_tokens=int(meta["max_output_tokens"]),
        text=m.group("body").strip(),
    )


def clear_cache() -> None:
    """Tests that change `pins.yaml` call this."""
    _pins.cache_clear()


__all__ = ["PROMPT_DIR", "Prompt", "PromptError", "clear_cache", "load_prompt"]

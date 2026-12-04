"""Capability profiles by model id (docs/LLM.md → ModelPort, step 2).

What a model can accept decides how `DeepSeekPort` builds a request. Ids and capabilities come
from DeepSeek's pricing page (checked 2026-12-04, see `prices.yaml`); re-verify before changing.
"""

from pydantic import BaseModel, ConfigDict


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    vision: bool  # accepts image input
    json_mode: bool = True  # response_format {"type": "json_object"}


PROFILES: dict[str, Profile] = {
    "deepseek-flash": Profile(vision=True),
    "deepseek-v4-pro": Profile(vision=False),
}


def profile_for(model: str) -> Profile:
    if model not in PROFILES:
        raise KeyError(f"no capability profile for model {model!r} in llm/profiles.py")
    return PROFILES[model]

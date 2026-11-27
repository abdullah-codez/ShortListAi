"""Process configuration. The only module that reads environment variables.

Values come from the environment, falling back to the repo-root `.env` (see `.env.example`).
Fields are added here as the tasks that use them land; unknown variables are ignored.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class ConfigError(RuntimeError):
    """A required setting is missing or invalid."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    database_url: str | None = None
    tectonic_bin: str = "tectonic"

    def require_database_url(self) -> str:
        """Return DATABASE_URL or fail loudly; there is no implicit localhost default."""
        if not self.database_url:
            raise ConfigError("DATABASE_URL is not set (copy .env.example to .env, or export it)")
        return self.database_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

"""Process configuration. The only module that reads environment variables.

Values come from the environment, falling back to the repo-root `.env` (see `.env.example`).
Fields are added here as the tasks that use them land; unknown variables are ignored.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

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
    compile_timeout_s: float = 20  # SECURITY.md
    # SECURITY.md. Each worker process runs one compile at a time; the deployment (M5-T3) runs
    # at most this many worker processes per container.
    compile_max_concurrency: int = 2
    storage_backend: Literal["local", "supabase"] = "local"  # supabase lands in M1-T10
    storage_local_dir: Path = REPO_ROOT / ".data" / "storage"  # LocalStorage root (dev/tests)

    def require_database_url(self) -> str:
        """Return DATABASE_URL or fail loudly; there is no implicit localhost default."""
        if not self.database_url:
            raise ConfigError("DATABASE_URL is not set (copy .env.example to .env, or export it)")
        return self.database_url


# Variables Tectonic may see (docs/SECURITY.md): enough to find itself, temp space and its bundle
# cache, and nothing else. Secrets such as DATABASE_URL or API keys never reach the compiler.
COMPILE_ENV_PASSTHROUGH = (
    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE",
    "LOCALAPPDATA", "APPDATA", "XDG_CACHE_HOME", "LANG", "TECTONIC_CACHE_DIR",
    # reaching the bundle host through the egress proxy (SECURITY.md)
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR",
)  # fmt: skip


def compile_env() -> dict[str, str]:
    """The minimal environment for a Tectonic subprocess, with untrusted mode forced on."""
    env = {k: os.environ[k] for k in COMPILE_ENV_PASSTHROUGH if k in os.environ}
    env["TECTONIC_UNTRUSTED_MODE"] = "1"
    return env


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

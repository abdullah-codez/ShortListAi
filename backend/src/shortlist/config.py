"""Process configuration. The only module that reads environment variables.

Values come from the environment, falling back to the repo-root `.env` (see `.env.example`).
Fields are added here as the tasks that use them land; unknown variables are ignored.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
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
    # The compiler container (infra/compiler.Dockerfile) bakes the bundle in and sets this, so a
    # compile never reaches the network (SECURITY.md → Compile sandbox, D-84).
    tectonic_only_cached: bool = False
    compile_timeout_s: float = 20  # SECURITY.md
    # SECURITY.md. Each worker process runs one compile at a time; the deployment (M5-T3) runs
    # at most this many worker processes per container.
    compile_max_concurrency: int = 2
    storage_backend: Literal["local", "supabase"] = "local"  # supabase lands in M1-T10
    storage_local_dir: Path = REPO_ROOT / ".data" / "storage"  # LocalStorage root (dev/tests)
    supabase_url: str | None = None
    supabase_service_role_key: SecretStr | None = None
    supabase_jwt_secret: SecretStr | None = None  # verifies user tokens (HS256, SECURITY.md)
    storage_bucket_uploads: str = "uploads"
    storage_bucket_outputs: str = "outputs"
    upload_max_mb: float = 5  # SECURITY.md → Uploads
    uploads_per_hour: int = 10  # SECURITY.md → Rate limits
    # SECURITY.md: an explicit allow-list, never "*" with credentials (v1 bug S3)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # docs/LLM.md. Model ids per role, verified against DeepSeek's pricing page (2026-12-04).
    deepseek_api_key: SecretStr | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    model_extract: str = "deepseek-flash"
    model_verify: str = "deepseek-flash"
    model_plan: str = "deepseek-v4-pro"
    model_write: str = "deepseek-v4-pro"
    context_max_chars: int = 8000  # the user's context text (.env.example)
    jd_max_chars: int = 20000  # a job description (tailor/jd.py)
    daily_tailor_runs_per_user: int = 10  # DECISIONS.md D-32
    llm_thinking: bool = False  # docs/LLM.md: off until an eval shows a gain
    llm_timeout_s: float = 45.0  # one request; the ingest budget is 60 s of wall time in total

    def require_jwt_secret(self) -> str:
        if self.supabase_jwt_secret is None or not self.supabase_jwt_secret.get_secret_value():
            raise ConfigError("SUPABASE_JWT_SECRET is not set: the API can't verify user tokens")
        return self.supabase_jwt_secret.get_secret_value()

    def model_for(self, role: str) -> str:
        models = {
            "extract": self.model_extract, "verify": self.model_verify,
            "plan": self.model_plan, "write": self.model_write,
        }  # fmt: skip
        return models[role]

    def require_deepseek_key(self) -> str:
        if self.deepseek_api_key is None or not self.deepseek_api_key.get_secret_value():
            raise ConfigError("DEEPSEEK_API_KEY is not set")
        return self.deepseek_api_key.get_secret_value()

    def cors_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        if "*" in origins:
            raise ConfigError("CORS_ORIGINS can't contain '*' (credentials are sent)")
        return origins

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

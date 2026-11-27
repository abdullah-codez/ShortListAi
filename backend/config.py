import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root or backend
BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BASE_DIR / ".env")

class Settings:
    PROJECT_NAME: str = "ShortListAI - ATS Resume Builder API"
    VERSION: str = "1.0.0"
    
    # LLM: DeepSeek is the only provider. Without a key every agent runs its
    # deterministic fallback.
    DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "").strip()
    DEEPSEEK_BASE_URL: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip()
    # "fast" tier: JD analysis, candidate profile, resume writing
    DEEPSEEK_FAST_MODEL: str = os.getenv("DEEPSEEK_FAST_MODEL", "deepseek-flash").strip()
    # "pro" tier: gap analysis / tailoring strategy
    DEEPSEEK_PRO_MODEL: str = os.getenv("DEEPSEEK_PRO_MODEL", "deepseek-v4-pro").strip()
    # DeepSeek V4 models "think" by default; reasoning tokens count against
    # max_tokens, so it is off unless explicitly enabled.
    DEEPSEEK_THINKING: bool = os.getenv("DEEPSEEK_THINKING", "false").strip().lower() in ("1", "true", "yes")

    # Supabase (hosted) for persistent sessions, quota, jobs and feedback.
    # Server-side key only (service_role / sb_secret_...): it bypasses RLS and
    # must never be shipped to the frontend. Leave blank to use in-memory
    # storage (state is lost on restart). SUPABASE_KEY is accepted as a
    # legacy name for the same value.
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    SUPABASE_SERVICE_ROLE_KEY: str = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY", "") or os.getenv("SUPABASE_KEY", "")
    ).strip()
    
    # Beta limits
    BETA_MAX_GENERATIONS: int = int(os.getenv("BETA_MAX_GENERATIONS", "2"))

    # Origins allowed to make credentialed cross-origin API calls
    # (comma-separated). The production build is served same-origin by the
    # backend itself, so only the Vite dev server needs to be listed.
    CORS_ORIGINS: list = [
        o.strip() for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
        ).split(",") if o.strip()
    ]
    
    # Local Storage & Output Dirs
    STORAGE_DIR: Path = PROJECT_ROOT / "storage"
    UPLOAD_DIR: Path = STORAGE_DIR / "uploads"
    OUTPUT_DIR: Path = STORAGE_DIR / "outputs"
    TEMP_DIR: Path = STORAGE_DIR / "temp"

settings = Settings()

# Ensure local runtime directories exist
for directory in [settings.STORAGE_DIR, settings.UPLOAD_DIR, settings.OUTPUT_DIR, settings.TEMP_DIR]:
    directory.mkdir(parents=True, exist_ok=True)


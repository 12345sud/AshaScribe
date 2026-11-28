"""Runtime configuration with safe zero-key defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_PLACEHOLDER_PREFIXES = ("your_", "placeholder", "changeme", "sk-xxx")


def _load_local_dotenv() -> None:
    """Load root .env into process env for local dev runs (ignored in pytest/Vercel)."""
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        return
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, val)


def _clean_key(raw: str | None) -> str | None:
    """Return stripped API key, ignoring empty strings and .env.example placeholders."""
    if not raw:
        return None
    val = raw.strip()
    if not val or any(val.lower().startswith(p) for p in _PLACEHOLDER_PREFIXES):
        return None
    return val


def _clean_mongo_uri(raw: str | None) -> str | None:
    """Return stripped MongoDB URI unless empty or template placeholder."""
    val = _clean_key(raw)
    if not val or "<db_password>" in val or "mongodb" not in val.lower():
        return None
    return val


@dataclass(frozen=True)
class Settings:
    port: int
    app_env: str
    db_path: Path
    mongodb_uri: str | None
    mongodb_db: str
    gemini_api_key: str | None
    openai_api_key: str | None
    wispr_api_key: str | None

    @property
    def cloud_llm_status(self) -> dict[str, object]:
        """Expose non-secret capability flags for the UI."""
        has_gemini = self.gemini_api_key is not None
        has_openai = self.openai_api_key is not None
        has_wispr = self.wispr_api_key is not None
        has_mongo = self.mongodb_uri is not None
        return {
            "gemini_configured": has_gemini,
            "openai_configured": has_openai,
            "wispr_configured": has_wispr,
            "mongodb_configured": has_mongo,
            "storage_backend": "MongoDB Atlas Cloud" if has_mongo else "SQLite Local (Zero-Key)",
            "active_engine": (
                "Gemini Cloud + Dialect Guardrails"
                if has_gemini
                else ("OpenAI Cloud + Dialect Guardrails" if has_openai else "Built-in Offline Dialect Engine")
            ),
            "cloud_key_message": (
                "Cloud LLM connected"
                if (has_gemini or has_openai)
                else "Cloud AI key not set — running built-in offline Hinglish/Dialect Clinical Engine"
            ),
        }


def get_settings() -> Settings:
    """Load settings fresh from environment variables."""
    _load_local_dotenv()
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        default_db = Path("/tmp/ashascribe.db")
    else:
        default_db = Path(__file__).resolve().parent.parent / "data" / "ashascribe.db"
    db_path = Path(os.getenv("DB_PATH", str(default_db)))
    return Settings(
        port=int(os.getenv("PORT", "3000")),
        app_env=os.getenv("APP_ENV", "development"),
        db_path=db_path,
        mongodb_uri=_clean_mongo_uri(os.getenv("MONGODB_URI")),
        mongodb_db=(os.getenv("MONGODB_DB") or "ashascribe").strip(),
        gemini_api_key=_clean_key(os.getenv("GEMINI_API_KEY")),
        openai_api_key=_clean_key(os.getenv("OPENAI_API_KEY")),
        wispr_api_key=_clean_key(os.getenv("WISPR_API_KEY")),
    )

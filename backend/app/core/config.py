"""Load settings from environment (backend/.env)."""
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


def _env_path() -> Path:
    """Resolve backend/.env when running from backend/ or repo root."""
    here = Path(__file__).resolve().parent
    backend = here.parent.parent  # backend/
    return backend / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_path(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    replicate_api_token: str = ""
    openai_api_key: str = ""
    gemini_api_key: str = ""  # Google Gemini for measurements + fit recommendation only
    openai_sizing_model: str = "gpt-4o-mini"  # optional: unused if using Gemini for sizing
    port: int = 8000
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def get_settings() -> Settings:
    return Settings()

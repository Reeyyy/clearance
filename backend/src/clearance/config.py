"""Settings, read from environment variables prefixed with CLEARANCE_."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLEARANCE_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://clearance:clearance@localhost:5432/clearance"
    company_dir: Path = REPO_ROOT / "company"
    model: str = "claude-opus-5-5"
    effort: Literal["low", "medium", "high"] = "medium"
    max_turns: int = 8
    static_dir: Path | None = None
    """The built frontend. When set, the API serves it at the root."""

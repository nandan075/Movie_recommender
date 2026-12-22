from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    artifact_dir: Path = Path("artifacts/final")
    load_model: bool = False
    log_level: Literal["debug", "log", "info", "warn", "error"] = "info"
    app_env: Literal["development", "test", "production"] = "development"
    ml_port: int = Field(8000, ge=1, le=65535)
    max_top_k: int = Field(50, ge=1, le=50)

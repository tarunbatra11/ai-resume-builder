from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI Resume Builder API"
    env: str = "development"
    data_dir: Path = Path("./data")
    database_url: str | None = None
    jwt_secret: str = "change-me-in-production-please-use-a-long-random-string"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 24 * 14
    reset_token_minutes: int = 30
    expose_reset_token: bool = True
    background_imports: bool = True
    max_upload_mb: int = 15
    max_batch_files: int = 10
    max_job_chars: int = 30000
    cors_origins: str = "*"
    job_fetch_timeout_seconds: float = 12.0
    job_fetch_max_bytes: int = 2_000_000
    llm_provider: str = "none"
    llm_api_key: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str | None = None

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'app.db').resolve()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

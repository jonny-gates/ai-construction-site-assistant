from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from the environment (one .env at the repo root)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    anthropic_api_key: str = ""
    openai_api_key: str = ""
    cohere_api_key: str = ""

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/site_assistant"
    media_dir: Path = Path("/data/media")
    photos_dir: Path = Path("/data/photos")

    # Model roles. Names are config, never hard-coded, so experiments can compare them.
    model_agent: str = "claude-sonnet-5-5"
    model_chat: str = "gpt-6-luna"
    model_vision: str = "claude-haiku-5-5"
    model_fast: str = "claude-haiku-5-5"
    model_transcribe: str = "gpt-transcribe"
    model_embedding: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    app_timezone: str = "Europe/London"

    # Langfuse Cloud. EU is the default; set LANGFUSE_BASE_URL for another region.
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    @property
    def psycopg_dsn(self) -> str:
        """Plain libpq DSN for the LangGraph checkpointer (no SQLAlchemy driver prefix)."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)

    @property
    def langfuse_configured(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()

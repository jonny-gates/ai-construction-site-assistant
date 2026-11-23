from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """Configuration from the environment (the repo-root .env, shared with the api)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = ""
    cohere_api_key: str = ""
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/site_assistant"
    model_embedding: str = "text-embedding-3-small"

    @property
    def psycopg_dsn(self) -> str:
        """Plain libpq DSN (no SQLAlchemy driver prefix)."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


config = Config()

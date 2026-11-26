from pathlib import Path

from site_api.config import Settings


def test_defaults_match_spec(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.chdir(Path(__file__).parent)  # no .env here
    s = Settings(_env_file=None)
    assert s.model_agent == "claude-sonnet-5-5"
    assert s.model_vision == "claude-haiku-5-5"
    assert s.model_fast == "claude-haiku-5-5"
    assert s.model_transcribe == "gpt-transcribe"
    assert s.model_embedding == "text-embedding-3-small"
    assert s.embedding_dim == 1536
    assert s.app_timezone == "Europe/London"
    assert s.langfuse_base_url == "https://cloud.langfuse.com"
    assert not s.langfuse_configured


def test_psycopg_dsn_strips_driver() -> None:
    s = Settings(_env_file=None, database_url="postgresql+psycopg://app:app@db:5432/site_assistant")
    assert s.psycopg_dsn == "postgresql://app:app@db:5432/site_assistant"

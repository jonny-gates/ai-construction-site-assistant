"""Model registry: one place that turns configured model names into clients."""

from __future__ import annotations

from langchain_anthropic import ChatAnthropic
from openai import OpenAI
from pydantic import SecretStr

from site_api.config import Settings


def fast_model(settings: Settings, max_tokens: int = 1024) -> ChatAnthropic:
    """Small, fast model for query parsing and chat titles (MODEL_FAST)."""
    return ChatAnthropic(
        model=settings.model_fast,
        api_key=SecretStr(settings.anthropic_api_key),
        max_tokens=max_tokens,
        timeout=60,
        stop=None,
    )


def openai_client(settings: Settings) -> OpenAI:
    """OpenAI SDK client for transcription and embeddings."""
    return OpenAI(api_key=settings.openai_api_key)

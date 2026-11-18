"""Langfuse client setup.

Graph and LangChain calls are traced by the LangChain callback handler; direct SDK
calls (transcription, embeddings) are wrapped with @observe.
"""

from __future__ import annotations

import logging

from langfuse import Langfuse, get_client
from langfuse.langchain import CallbackHandler

from site_api.config import Settings

log = logging.getLogger(__name__)


def init_langfuse(settings: Settings) -> Langfuse | None:
    """Create the process-wide Langfuse client. Returns None when keys are not set."""
    if not settings.langfuse_configured:
        log.warning("Langfuse keys not set; tracing disabled")
        return None
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_host,
    )


def langchain_handler() -> CallbackHandler:
    return CallbackHandler()


def flush() -> None:
    get_client().flush()

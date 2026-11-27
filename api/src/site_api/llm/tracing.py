"""Langfuse client setup.

Each chat turn is one trace (see chat_turn). Inside it, graph and LangChain calls are traced by the
LangChain callback handler, and calls made outside LangChain (embeddings, retrieval, reranking)
are recorded where they happen with start_as_current_observation.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langfuse import Langfuse, LangfuseSpan, get_client, propagate_attributes
from langfuse.langchain import CallbackHandler

from site_api.config import Settings

log = logging.getLogger(__name__)

CHAT_TURN_TRACE_NAME = "answer-chat-message"


def init_langfuse(settings: Settings) -> Langfuse | None:
    """Create the process-wide Langfuse client. Returns None when keys are not set."""
    if not settings.langfuse_configured:
        log.warning("Langfuse keys not set; tracing disabled and the agents can't fetch prompts")
        return None
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_base_url,
    )


def langchain_handler() -> CallbackHandler:
    return CallbackHandler()


@dataclass
class ChatTurn:
    """One chat turn being traced: the callbacks to run the graph with, and where the reply goes."""

    callbacks: list[BaseCallbackHandler] = field(default_factory=list)
    span: LangfuseSpan | None = None

    def set_output(self, answer: str) -> None:
        """Record the assistant's reply as the trace's output."""
        if self.span is not None:
            self.span.update(output=answer)


@contextmanager
def chat_turn(settings: Settings, chat_id: Any, user_message: str) -> Iterator[ChatTurn]:
    """Trace one chat turn: one trace per turn, one Langfuse session per chat.

    Everything that runs inside the block joins the same trace and session, including the steps
    LangChain doesn't see (photo search, embedding, reranking). The trace shows the user's message
    as its input and, once set_output is called, the reply as its output.

    When Langfuse is not configured the block runs untraced.
    """
    if not settings.langfuse_configured:
        yield ChatTurn()
        return
    with (
        propagate_attributes(session_id=str(chat_id), trace_name=CHAT_TURN_TRACE_NAME),
        get_client().start_as_current_observation(
            name=CHAT_TURN_TRACE_NAME, input=user_message
        ) as span,
    ):
        yield ChatTurn(callbacks=[langchain_handler()], span=span)


def flush() -> None:
    get_client().flush()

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
FEEDBACK_SCORE_NAME = "user-feedback"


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
def chat_turn(
    settings: Settings, chat_id: Any, user_message: str, trace_name: str = CHAT_TURN_TRACE_NAME
) -> Iterator[ChatTurn]:
    """Trace one chat turn: one trace per turn, one Langfuse session per chat.

    Everything that runs inside the block joins the same trace and session, including the steps
    LangChain doesn't see (photo search, embedding, reranking). The trace shows the user's message
    as its input and, once set_output is called, the reply as its output.

    `trace_name` is for work on a chat that isn't the answer itself (naming the chat): it gets a
    trace of its own in the same session, so the answer's trace holds only the answer.

    When Langfuse is not configured the block runs untraced.
    """
    if not settings.langfuse_configured:
        yield ChatTurn()
        return
    with (
        propagate_attributes(session_id=str(chat_id), trace_name=trace_name),
        get_client().start_as_current_observation(name=trace_name, input=user_message) as span,
    ):
        yield ChatTurn(callbacks=[langchain_handler()], span=span)


def record_feedback(trace_id: str, positive: bool, comment: str | None) -> None:
    """Attach the user's thumbs up/down (and comment, if any) to a chat turn's trace as a score.

    The score id is the same every time for a trace, so sending again (the comment arrives after
    the thumb, or the user changes their mind) updates the one score instead of adding another.
    Langfuse replaces the whole score, so each call has to carry both the thumb and the comment.
    """
    get_client().create_score(
        trace_id=trace_id,
        name=FEEDBACK_SCORE_NAME,
        value=1 if positive else 0,
        data_type="BOOLEAN",
        comment=comment,
        score_id=f"{FEEDBACK_SCORE_NAME}-{trace_id}",
    )


def flush() -> None:
    get_client().flush()

from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient, Message, Photo

HISTORY_HEIGHT = 560


def latest_photos(messages: list[Message]) -> list[Photo]:
    """The photos behind the chat's latest answer, which are the ones the gallery shows."""
    return messages[-1].photos if messages else []


def _render_message(message: Message) -> None:
    # Text only: a message's photos are shown in the gallery panel, not here.
    with st.chat_message(message.role):
        st.markdown(message.content)


def _stream_reply(client: ApiClient, chat_id: str, prompt: str) -> Message | None:
    """Show each agent step in a status box as it streams in, then the answer below it.
    Returns the answer, or None if the turn failed."""
    status = st.status("Thinking…", expanded=True)
    reply = None
    for event in client.stream_message(chat_id, prompt):
        match event["type"]:
            case "step":
                status.write(event["text"])
            case "final_answer":
                status.update(label="Answered", state="complete", expanded=False)
                reply = Message.model_validate(event["message"])
                st.markdown(reply.content)
            case "error":
                status.update(label="Something went wrong", state="error")
                st.error(event["detail"])
    return reply


def render_chat(client: ApiClient, messages: list[Message]) -> None:
    """The active chat. `messages` is the chat as app.py loaded it from the API for this run."""
    chat_id = st.session_state["chat_id"]

    # st.chat_input only pins to the bottom at top level, so the history gets a
    # fixed-height scrollable container with the input directly beneath it.
    history = st.container(height=HISTORY_HEIGHT, border=True)
    with history:
        if chat_id is None:
            st.info("Start a new chat or pick one from the left.")
        for message in messages:
            _render_message(message)

    prompt = st.chat_input("Ask about tasks, records or site photos", disabled=chat_id is None)
    if prompt:
        with history:
            _render_message(Message(role="user", content=prompt))
            with st.chat_message("assistant"):
                reply = _stream_reply(client, chat_id, prompt)
        # Rerun only when the answer changes what the gallery shows: the rerun reloads the chat
        # from the API and lays the page out again with the new photos. Otherwise there is no
        # rerun, so the status box stays on screen until the next one.
        if reply is not None and reply.photos != latest_photos(messages):
            st.rerun()

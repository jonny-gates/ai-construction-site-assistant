from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient, Message

HISTORY_HEIGHT = 560
PHOTO_WIDTH = 220


@st.cache_data(show_spinner=False)
def _photo(_client: ApiClient, image_file: str) -> bytes:
    return _client.photo(image_file)


def _render_message(client: ApiClient, message: Message) -> None:
    with st.chat_message(message.role):
        st.markdown(message.content)
        if message.photos:
            st.image(
                [_photo(client, photo.image_file) for photo in message.photos],
                caption=[f"Photo {photo.id}" for photo in message.photos],
                width=PHOTO_WIDTH,
            )


def render_chat(client: ApiClient) -> None:
    chat_id = st.session_state["chat_id"]

    # st.chat_input only pins to the bottom at top level, so the history gets a
    # fixed-height scrollable container with the input directly beneath it.
    history = st.container(height=HISTORY_HEIGHT, border=True)
    with history:
        if chat_id is None:
            st.info("Start a new chat or pick one from the left.")
        else:
            # The API keeps each chat (in the LangGraph checkpointer), so every rerun reloads it.
            for message in client.list_messages(chat_id):
                _render_message(client, message)

    prompt = st.chat_input("Ask anything, or search the site photos", disabled=chat_id is None)
    if prompt:
        with history:
            _render_message(client, Message(role="user", content=prompt))
            with st.spinner("Thinking…"):
                client.send_message(chat_id, prompt)
        st.rerun()

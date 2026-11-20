from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient

HISTORY_HEIGHT = 560
PHOTO_WIDTH = 220


@st.cache_data(show_spinner=False)
def _photo(_client: ApiClient, image_file: str) -> bytes:
    return _client.photo(image_file)


def _render_message(client: ApiClient, message: dict) -> None:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        photos = message.get("photos", [])
        if photos:
            st.image(
                [_photo(client, photo["image_file"]) for photo in photos],
                caption=[
                    f"Photo {photo['id']} · relevance {photo['relevance']}" for photo in photos
                ],
                width=PHOTO_WIDTH,
            )


def render_chat(client: ApiClient) -> None:
    chat_id = st.session_state["chat_id"]
    # Each chat's messages live in this browser session only. The API is stateless, so every
    # turn sends it the whole conversation.
    messages = st.session_state.setdefault("messages", {}).setdefault(chat_id, [])

    # st.chat_input only pins to the bottom at top level, so the history gets a
    # fixed-height scrollable container with the input directly beneath it.
    history = st.container(height=HISTORY_HEIGHT, border=True)
    with history:
        if chat_id is None:
            st.info("Start a new chat or pick one from the left.")
        for message in messages:
            _render_message(client, message)

    prompt = st.chat_input("Ask anything, or search the site photos", disabled=chat_id is None)
    if prompt:
        messages.append({"role": "user", "content": prompt})
        with history:
            _render_message(client, messages[-1])
            with st.spinner("Thinking…"):
                reply = client.reply(
                    [{"role": m["role"], "content": m["content"]} for m in messages]
                )
        messages.append(
            {
                "role": "assistant",
                "content": reply.answer,
                "photos": [photo.model_dump() for photo in reply.photos],
            }
        )
        st.rerun()

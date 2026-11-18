from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient

HISTORY_HEIGHT = 560


def render_chat(client: ApiClient) -> None:
    chat_id = st.session_state["chat_id"]

    # st.chat_input only pins to the bottom at top level, so the history gets a
    # fixed-height scrollable container with the input directly beneath it.
    history = st.container(height=HISTORY_HEIGHT, border=True)
    with history:
        if chat_id is None:
            st.info("Start a new chat or pick one from the left.")
        else:
            st.caption(f"Chat `{chat_id}`")
            st.markdown("No messages yet. Sending messages arrives in M1.")

    submitted = st.chat_input(
        "Describe what happened on site, add photos, or record a voice note",
        accept_file="multiple",
        accept_audio=True,
        disabled=chat_id is None,
    )
    if submitted is not None:
        st.toast("Messaging is wired up in M1 (text) and M2 (photos and voice).")

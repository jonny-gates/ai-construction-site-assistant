"""Entry point: three-panel layout and panel state.

Left: chats (st.sidebar). Middle: the active chat. Right: the photo gallery for
the latest answer and the action panel, rendered as a second column only while
there are photos to show or something to review.
"""

from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient
from site_ui.components.action_panel import render_action_panel
from site_ui.components.chat import latest_photos, render_chat
from site_ui.components.gallery import render_gallery
from site_ui.components.sidebar import render_sidebar
from site_ui.config import get_settings


@st.cache_resource
def get_client() -> ApiClient:
    return ApiClient(get_settings().api_base_url)


def init_state() -> None:
    st.session_state.setdefault("chat_id", None)
    # panel: None (closed) or {"mode": "record" | "photo" | "queue", ...}
    st.session_state.setdefault("panel", None)


def main() -> None:
    st.set_page_config(page_title="Site Assistant", page_icon="🏗️", layout="wide")
    init_state()
    client = get_client()

    render_sidebar(client)

    # The API keeps each chat (in the LangGraph checkpointer), so every rerun reloads it. The
    # gallery is worked out from the same messages, so it always matches the chat's saved state.
    chat_id = st.session_state["chat_id"]
    messages = client.list_messages(chat_id) if chat_id else []
    photos = latest_photos(messages)

    if photos or st.session_state["panel"] is not None:
        chat_col, panel_col = st.columns([3, 2], gap="medium")
        with chat_col:
            render_chat(client, messages)
        with panel_col:
            if photos:
                render_gallery(client, photos)
            if st.session_state["panel"] is not None:
                render_action_panel()
    else:
        render_chat(client, messages)


main()

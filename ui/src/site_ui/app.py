"""Entry point: three-panel layout and panel state.

Left: chats (st.sidebar). Middle: the active chat. Right: the action panel,
rendered as a second column only while there is something to review.
"""

from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient
from site_ui.components.action_panel import render_action_panel
from site_ui.components.chat import render_chat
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

    if st.session_state["panel"] is not None:
        chat_col, panel_col = st.columns([3, 2], gap="medium")
        with chat_col:
            render_chat(client)
        with panel_col:
            render_action_panel()
    else:
        render_chat(client)


main()

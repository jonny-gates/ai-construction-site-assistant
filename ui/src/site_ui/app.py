"""Entry point: three-panel layout and panel state.

Left: chats (st.sidebar). Middle: the active chat. Right: the records and photos
behind the latest answer (as tabs when there are both) and the action panel,
rendered as a second column only while there is something to show or review.
"""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from site_ui.api_client import ApiClient
from site_ui.components.action_panel import render_action_panel
from site_ui.components.chat import latest_photos, latest_records, render_chat
from site_ui.components.gallery import render_gallery
from site_ui.components.records import render_records
from site_ui.components.sidebar import render_sidebar
from site_ui.config import get_settings


@st.cache_resource
def get_client() -> ApiClient:
    return ApiClient(get_settings().api_base_url)


def init_state() -> None:
    st.session_state.setdefault("chat_id", None)
    # panel: None (closed) or {"mode": "record" | "photo" | "queue", ...}
    st.session_state.setdefault("panel", None)


def render_panels(panels: dict[str, Callable[[], None]]) -> None:
    """Draw the panels, given as {title: function that draws it}. One panel gets its title as a
    heading; several become tabs, opening on the first."""
    if len(panels) == 1:
        ((title, render),) = panels.items()
        st.subheader(title)
        render()
    elif panels:
        for tab, render in zip(st.tabs(list(panels)), panels.values(), strict=True):
            with tab:
                render()


def main() -> None:
    st.set_page_config(page_title="Site Assistant", page_icon="🏗️", layout="wide")
    init_state()
    client = get_client()

    render_sidebar(client)

    # The API keeps each chat (in the LangGraph checkpointer), so every rerun reloads it. The
    # panels are worked out from the same messages, so they always match the chat's saved state.
    chat_id = st.session_state["chat_id"]
    messages = client.list_messages(chat_id) if chat_id else []
    records = latest_records(messages)
    photos = latest_photos(messages)

    # Records first: an answer about records brings their evidence photos along with it.
    panels: dict[str, Callable[[], None]] = {}
    if records:
        panels[f"Records ({len(records)})"] = lambda: render_records(records)
    if photos:
        panels[f"Photos ({len(photos)})"] = lambda: render_gallery(client, photos)

    if panels or st.session_state["panel"] is not None:
        chat_col, panel_col = st.columns([3, 2], gap="medium")
        with chat_col:
            render_chat(client, messages)
        with panel_col:
            render_panels(panels)
            if st.session_state["panel"] is not None:
                render_action_panel()
    else:
        render_chat(client, messages)


main()

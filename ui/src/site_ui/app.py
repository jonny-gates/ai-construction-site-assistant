"""Entry point: the frame every page shares, and the navigation between pages.

The sidebar (page links, then chats) is drawn on every page. The main area is whichever page
is current: Chat at /, Tasks at /tasks.
"""

from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient
from site_ui.components.sidebar import render_sidebar
from site_ui.config import get_settings
from site_ui.views.chat import render_chat_page
from site_ui.views.tasks import render_tasks_page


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

    # Named functions, not lambdas: a page's URL comes from its function's name.
    def chat() -> None:
        render_chat_page(client)

    def tasks() -> None:
        render_tasks_page(client)

    chat_page = st.Page(chat, title="Chat", icon=":material/chat:", default=True)
    tasks_page = st.Page(tasks, title="Tasks", icon=":material/checklist:")
    # Hidden, because the sidebar draws its own page links, under the app's title.
    page = st.navigation([chat_page, tasks_page], position="hidden")

    render_sidebar(client, chat_page, tasks_page)
    page.run()


main()

from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient, ApiError, ChatSummary


@st.cache_data(ttl=5, show_spinner=False)
def _cached_chats(_client: ApiClient) -> list[ChatSummary]:
    return _client.list_chats()


def render_sidebar(client: ApiClient) -> None:
    with st.sidebar:
        st.title("Site Assistant")

        if st.button("New chat", type="primary", use_container_width=True):
            try:
                chat = client.create_chat()
            except ApiError as exc:
                st.error(str(exc))
            else:
                st.session_state["chat_id"] = chat.id
                st.session_state["panel"] = None
                _cached_chats.clear()
                st.rerun()

        try:
            chats = _cached_chats(client)
        except ApiError as exc:
            st.error(str(exc))
            chats = []

        if not chats:
            st.caption("No chats yet.")
        for chat in chats:
            is_active = chat.id == st.session_state["chat_id"]
            label = f"{chat.title}\n\n{chat.updated_at:%a %d %b %H:%M}"
            if st.button(
                label,
                key=f"chat-{chat.id}",
                type="secondary" if not is_active else "primary",
                use_container_width=True,
            ):
                st.session_state["chat_id"] = chat.id
                st.session_state["panel"] = None
                st.rerun()

        with st.expander("Developer"):
            try:
                health = client.health()
            except ApiError as exc:
                st.error(str(exc))
            else:
                icon = "✅" if health.status == "ok" else "❌"
                st.write(
                    f"{icon} API `{health.status}` · db `{health.database}` "
                    f"· pgvector `{health.pgvector}`"
                )
            panel_open = st.toggle("Show action panel", value=st.session_state["panel"] is not None)
            if panel_open and st.session_state["panel"] is None:
                st.session_state["panel"] = {"mode": "queue"}
                st.rerun()
            if not panel_open and st.session_state["panel"] is not None:
                st.session_state["panel"] = None
                st.rerun()

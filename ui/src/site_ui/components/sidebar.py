from __future__ import annotations

import streamlit as st
from streamlit.navigation.page import StreamlitPage

from site_ui.api_client import ApiClient, ApiError, ChatSummary


@st.cache_data(ttl=5, show_spinner=False)
def _cached_chats(_client: ApiClient) -> list[ChatSummary]:
    return _client.list_chats()


def refresh_chats() -> None:
    """Forget the cached chat list, so the next run asks the API for it again. For when a chat
    has just been added, named or deleted."""
    _cached_chats.clear()


@st.dialog("Delete chat?")
def _confirm_delete(client: ApiClient, chat: ChatSummary) -> None:
    """Asked first, so one stray click on the bin can't lose a chat."""
    st.write(f"**{chat.title}** and its messages will be deleted. This can't be undone.")
    st.caption("Records and tasks it created stay in the site log.")
    cancel_col, delete_col = st.columns(2)
    if cancel_col.button("Cancel", use_container_width=True):
        st.rerun()
    if delete_col.button("Delete", type="primary", use_container_width=True):
        try:
            client.delete_chat(chat.id)
        except ApiError as exc:
            st.error(str(exc))
            return
        if st.session_state["chat_id"] == chat.id:
            st.session_state["chat_id"] = None
            st.session_state["panel"] = None
        refresh_chats()
        st.rerun()


def _tasks_label(client: ApiClient) -> str:
    """ "Tasks (3)" while there are open tasks, so the count shows from every page."""
    try:
        open_count = sum(not task.completed for task in client.list_tasks())
    except ApiError:
        return "Tasks"
    return f"Tasks ({open_count})" if open_count else "Tasks"


def render_sidebar(client: ApiClient, chat_page: StreamlitPage, tasks_page: StreamlitPage) -> None:
    """Drawn on every page: the page links, then the chats. Picking a chat opens the Chat page."""
    with st.sidebar:
        st.title("Site Assistant")

        st.page_link(chat_page)
        st.page_link(tasks_page, label=_tasks_label(client))

        if st.button("New chat", type="primary", use_container_width=True):
            try:
                chat = client.create_chat()
            except ApiError as exc:
                st.error(str(exc))
            else:
                st.session_state["chat_id"] = chat.id
                st.session_state["panel"] = None
                refresh_chats()
                st.switch_page(chat_page)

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
            # Not wrap=False: that gives each column a 128px minimum, so the bin takes half the
            # sidebar. The cost is that on a phone the bin sits under its chat, not beside it.
            open_col, delete_col = st.columns([6, 1], gap="xxsmall", vertical_alignment="center")
            with open_col:
                if st.button(
                    label,
                    key=f"chat-{chat.id}",
                    type="secondary" if not is_active else "primary",
                    use_container_width=True,
                ):
                    st.session_state["chat_id"] = chat.id
                    st.session_state["panel"] = None
                    st.switch_page(chat_page)
            if delete_col.button(
                "",
                key=f"delete-{chat.id}",
                icon=":material/delete:",
                type="tertiary",
                help="Delete chat",
            ):
                _confirm_delete(client, chat)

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

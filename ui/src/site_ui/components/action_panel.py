from __future__ import annotations

import streamlit as st


def render_action_panel() -> None:
    panel = st.session_state["panel"] or {}
    mode = panel.get("mode", "queue")

    header, close = st.columns([5, 1])
    with header:
        st.subheader(
            {"record": "Review record", "photo": "Photo", "queue": "Pending records"}.get(
                mode, "Panel"
            )
        )
    with close:
        if st.button("✕", key="close-panel", help="Close"):
            st.session_state["panel"] = None
            st.rerun()

    if mode == "queue":
        st.caption("Nothing to review yet. Suggested records appear here from M3.")
    elif mode == "record":
        st.caption("Record review form arrives in M3.")
    elif mode == "photo":
        st.caption("Photo detail arrives in M2.")

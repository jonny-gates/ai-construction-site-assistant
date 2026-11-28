from __future__ import annotations

import streamlit as st

from site_ui.api_client import Record
from site_ui.components.gallery import GALLERY_HEIGHT

# Badge colour for the record types worth spotting at a glance; the rest are grey.
TYPE_COLOURS = {"progress": "green", "delay": "orange", "safety": "red"}


def _label(name: str) -> str:
    """ "people_hours" -> "People hours"."""
    return name.replace("_", " ").capitalize()


def render_records(records: list[Record]) -> None:
    """The site records behind the chat's latest answer, as a list of cards."""
    with st.container(height=GALLERY_HEIGHT, border=True):
        for record in records:
            with st.container(border=True):
                colour = TYPE_COLOURS.get(record.type, "gray")
                st.markdown(
                    f":{colour}-badge[{_label(record.type)}] :gray[{record.date:%a %d %b %Y}]"
                )
                st.markdown(f"**{record.short_description}**")
                if record.description:
                    st.markdown(record.description)
                if record.meta_data:
                    st.caption(" · ".join(f"{_label(k)}: {v}" for k, v in record.meta_data.items()))
                if record.photo_ids:
                    # The same names as the captions in the photo gallery.
                    st.caption("📎 " + ", ".join(f"Photo {i}" for i in record.photo_ids))

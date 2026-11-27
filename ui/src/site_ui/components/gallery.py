from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient, Photo

GALLERY_HEIGHT = 560  # the same as the chat history beside it
COLUMNS = 2


@st.cache_data(show_spinner=False)
def _photo(_client: ApiClient, image_file: str) -> bytes:
    return _client.photo(image_file)


def render_gallery(client: ApiClient, photos: list[Photo]) -> None:
    """The photos behind the chat's latest answer, as a grid."""
    st.subheader(f"Photos ({len(photos)})")
    with st.container(height=GALLERY_HEIGHT, border=True):
        columns = st.columns(COLUMNS)
        for index, photo in enumerate(photos):
            with columns[index % COLUMNS]:
                st.image(
                    _photo(client, photo.image_file),
                    caption=f"Photo {photo.id}",
                    width="stretch",
                )

from __future__ import annotations

import streamlit as st

from site_ui.api_client import ApiClient, ApiError, Message, Photo, Record
from site_ui.components.sidebar import refresh_chats

HISTORY_HEIGHT = 560
PHOTO_TYPES = ["jpg", "jpeg", "png", "heic", "webp"]  # what the chat box lets you attach


def latest_photos(messages: list[Message]) -> list[Photo]:
    """The photos behind the chat's latest answer, which are the ones the gallery shows."""
    return messages[-1].photos if messages else []


def latest_records(messages: list[Message]) -> list[Record]:
    """The site records behind the chat's latest answer, which are the ones the records panel
    shows."""
    return messages[-1].records if messages else []


def _send_feedback(client: ApiClient, trace_id: str) -> None:
    """Runs when the thumb or the comment changes. Both send the whole feedback, because the API
    replaces what it had for this answer."""
    rating = st.session_state[f"feedback-{trace_id}"]  # 1 thumbs up, 0 thumbs down
    if rating is None:  # the selected thumb was clicked again, which clears it
        return
    comment = st.session_state.get(f"feedback-comment-{trace_id}") or None
    try:
        client.send_feedback(trace_id, positive=rating == 1, comment=comment)
    except ApiError as exc:
        st.toast(f"Couldn't send feedback: {exc}")
    else:
        if comment:
            st.toast("Thanks for the feedback")


def _render_feedback(client: ApiClient, message: Message) -> None:
    """Thumbs under an answer, then a comment box once one is picked."""
    if message.trace_id is None:  # a user message, or an answer that wasn't traced
        return
    # Keyed by trace, so the widgets keep their state whether the answer was just streamed or
    # is drawn again from the chat's history on the next rerun.
    key = f"feedback-{message.trace_id}"
    st.feedback("thumbs", key=key, on_change=_send_feedback, args=(client, message.trace_id))
    if st.session_state.get(key) is not None:
        st.text_input(
            "Comment",
            key=f"feedback-comment-{message.trace_id}",
            placeholder="Add a comment (optional) and press Enter",
            label_visibility="collapsed",
            on_change=_send_feedback,
            args=(client, message.trace_id),
        )


def _render_message(client: ApiClient, message: Message) -> None:
    # Text only: a message's photos and records are shown in the panels on the right, not here.
    with st.chat_message(message.role):
        st.markdown(message.content)
        if message.role == "user" and message.photos:
            count = len(message.photos)
            st.caption(f"📎 {count} photo{'s' if count > 1 else ''} attached")
        _render_feedback(client, message)


def _stream_reply(
    client: ApiClient, chat_id: str, prompt: str, photo_ids: list[int]
) -> tuple[Message | None, bool]:
    """Show each agent step in a status box as it streams in, then the answer below it.
    Returns the answer (None if the turn failed), and whether the chat was given a name."""
    status = st.status("Thinking…", expanded=True)
    reply = None
    named = False
    for event in client.stream_message(chat_id, prompt, photo_ids):
        match event["type"]:
            case "step":
                status.write(event["text"])
            case "final_answer":
                status.update(label="Answered", state="complete", expanded=False)
                reply = Message.model_validate(event["message"])
                st.markdown(reply.content)
                _render_feedback(client, reply)
            case "error":
                status.update(label="Something went wrong", state="error")
                st.error(event["detail"])
            case "title":  # the chat's first message: the API has named the chat after it
                named = True
    return reply, named


def render_chat(client: ApiClient, messages: list[Message]) -> None:
    """The active chat. `messages` is the chat as app.py loaded it from the API for this run."""
    chat_id = st.session_state["chat_id"]

    # st.chat_input only pins to the bottom at top level, so the history gets a
    # fixed-height scrollable container with the input directly beneath it.
    history = st.container(height=HISTORY_HEIGHT, border=True)
    with history:
        if chat_id is None:
            st.info("Start a new chat or pick one from the left.")
        for message in messages:
            _render_message(client, message)

    # With accept_file, what comes back has the typed text and the attached files, either of
    # which can be empty.
    prompt = st.chat_input(
        "Ask about tasks, records or site photos",
        disabled=chat_id is None,
        accept_file="multiple",
        file_type=PHOTO_TYPES,
    )
    if prompt:
        text = prompt.text or "Here are some photos."
        with history:
            photos: list[Photo] = []
            if prompt.files:
                try:
                    with st.spinner("Adding photos to the library…"):
                        photos = client.upload_photos(
                            [(file.name, file.getvalue()) for file in prompt.files]
                        )
                except ApiError as exc:
                    st.error(f"Couldn't add the photos, so the message wasn't sent: {exc}")
                    return
            _render_message(client, Message(role="user", content=text, photos=photos))
            with st.chat_message("assistant"):
                reply, named = _stream_reply(client, chat_id, text, [photo.id for photo in photos])
        if named:
            refresh_chats()  # the sidebar was drawn before the chat had its name
        # Rerun only when the answer changes what the rest of the page shows: the panels on the
        # right (the rerun reloads the chat from the API and lays the page out again with the new
        # photos and records) or the chat's name in the sidebar. Otherwise there is no rerun, so
        # the status box stays on screen until the next one.
        shown = (latest_photos(messages), latest_records(messages))
        if reply is not None and (named or (reply.photos, reply.records) != shown):
            st.rerun()

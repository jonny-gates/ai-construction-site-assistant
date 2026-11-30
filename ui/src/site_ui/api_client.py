"""httpx client for the API. The UI never imports API code; everything comes over HTTP."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator
from datetime import datetime
from typing import Any

import httpx
from pydantic import BaseModel


class ChatSummary(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class HealthStatus(BaseModel):
    status: str
    database: bool
    pgvector: str | None = None


class Photo(BaseModel):
    id: int
    image_file: str
    description: str


class Record(BaseModel):
    """An entry in the site log."""

    id: str
    date: dt.date  # the day it happened
    type: str  # progress, delay, safety, people_hours, equipment, materials or note
    short_description: str
    description: str | None = None
    meta_data: dict[str, Any] = {}
    photo_ids: list[int] = []


class Task(BaseModel):
    """A to-do item."""

    id: str
    description: str
    completed: bool
    due_at: datetime | None = None
    created_at: datetime


class Message(BaseModel):
    role: str
    content: str
    photos: list[Photo] = []
    records: list[Record] = []
    # Set on assistant answers: the Langfuse trace to attach the user's feedback to.
    trace_id: str | None = None


class ApiError(Exception):
    """The API returned an error or could not be reached."""


class ApiClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=10.0, transport=transport)

    def health(self) -> HealthStatus:
        try:
            response = self._http.get("/health")
        except httpx.HTTPError as exc:
            raise ApiError(f"API unreachable: {exc}") from exc
        # /health returns 503 with the same body shape when a check fails.
        return HealthStatus.model_validate(response.json())

    def list_chats(self) -> list[ChatSummary]:
        data = self._request("GET", "/chats")
        if not isinstance(data, list):
            raise ApiError("GET /chats returned a non-list body")
        return [ChatSummary.model_validate(item) for item in data]

    def create_chat(self, title: str | None = None) -> ChatSummary:
        payload = {"title": title} if title else {}
        return ChatSummary.model_validate(self._request("POST", "/chats", json=payload))

    def delete_chat(self, chat_id: str) -> None:
        """Delete a chat and its messages for good."""
        self._request("DELETE", f"/chats/{chat_id}")

    def list_messages(self, chat_id: str) -> list[Message]:
        data = self._request("GET", f"/chats/{chat_id}/messages")
        return [Message.model_validate(item) for item in data]

    def upload_photos(self, files: list[tuple[str, bytes]]) -> list[Photo]:
        """Add photos, given as (file name, contents), to the photo library. The API describes
        each one so it can be searched for, which takes a few seconds a photo."""
        try:
            response = self._http.post(
                "/photos", files=[("files", file) for file in files], timeout=120
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ApiError(f"POST /photos failed: {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise ApiError(f"API unreachable: {exc}") from exc
        return [Photo.model_validate(item) for item in response.json()]

    def stream_message(
        self, chat_id: str, content: str, photo_ids: list[int] | None = None
    ) -> Iterator[dict[str, Any]]:
        """Send one message (the API remembers the rest of the chat) and yield the agent's
        events as they arrive: a step for each thing it does, then final_answer (or error).
        `photo_ids` are the photos attached to the message, from upload_photos."""
        payload: dict[str, Any] = {"content": content}
        if photo_ids:
            payload["photo_ids"] = photo_ids
        # With a stream, the timeout is the longest wait between chunks, not for the whole
        # reply. A model call plus a rerank can still take a while, so allow more than 10s.
        with self._http.stream(
            "POST", f"/chats/{chat_id}/messages/stream", json=payload, timeout=120
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("data: "):  # blank lines separate the events
                    yield json.loads(line.removeprefix("data: "))

    def send_feedback(self, trace_id: str, positive: bool, comment: str | None = None) -> None:
        """Rate an answer. Sending again for the same trace replaces the earlier feedback, so
        always send the thumb and the comment together."""
        self._request(
            "POST",
            "/feedback",
            json={"trace_id": trace_id, "positive": positive, "comment": comment},
        )

    def list_tasks(self) -> list[Task]:
        """Every task: open ones first, soonest due first."""
        data = self._request("GET", "/tasks")
        if not isinstance(data, list):
            raise ApiError("GET /tasks returned a non-list body")
        return [Task.model_validate(item) for item in data]

    def create_task(self, description: str, due_at: datetime | None = None) -> Task:
        payload = {"description": description, "due_at": due_at.isoformat() if due_at else None}
        return Task.model_validate(self._request("POST", "/tasks", json=payload))

    def set_task_completed(self, task_id: str, completed: bool) -> Task:
        """Tick a task off, or untick it to reopen it."""
        payload = {"completed": completed}
        return Task.model_validate(self._request("PATCH", f"/tasks/{task_id}", json=payload))

    def photo(self, image_file: str) -> bytes:
        return self._http.get(f"/photos/{image_file}").content

    def _request(self, method: str, path: str, json: object | None = None) -> object:
        try:
            response = self._http.request(method, path, json=json)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ApiError(f"{method} {path} failed: {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise ApiError(f"API unreachable: {exc}") from exc
        if response.status_code == httpx.codes.NO_CONTENT:
            return None
        return response.json()

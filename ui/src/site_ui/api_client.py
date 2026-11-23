"""httpx client for the API. The UI never imports API code; everything comes over HTTP."""

from __future__ import annotations

from datetime import datetime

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


class Message(BaseModel):
    role: str
    content: str
    photos: list[Photo] = []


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

    def list_messages(self, chat_id: str) -> list[Message]:
        data = self._request("GET", f"/chats/{chat_id}/messages")
        return [Message.model_validate(item) for item in data]

    def send_message(self, chat_id: str, content: str) -> Message:
        """Send one message; the API remembers the rest of the chat. Returns the answer."""
        # A turn that searches photos makes two model calls plus a rerank, so allow far more
        # than the 10s default.
        response = self._http.post(
            f"/chats/{chat_id}/messages", json={"content": content}, timeout=120
        )
        response.raise_for_status()
        return Message.model_validate(response.json())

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
        return response.json()

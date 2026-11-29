from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import FastAPI
from httpx import AsyncClient

from site_api.db.models import Chat
from site_api.routers.chats import get_chat_repository


class FakeChatRepository:
    def __init__(self) -> None:
        self.chats: list[Chat] = []

    async def list_active(self) -> list[Chat]:
        return [c for c in self.chats if c.archived_at is None]

    async def create(self, title: str | None = None) -> Chat:
        now = datetime.now(tz=UTC)
        chat = Chat(id=uuid.uuid4(), title=title or "New chat", created_at=now, updated_at=now)
        self.chats.append(chat)
        return chat


async def test_create_and_list_chats(app: FastAPI, client: AsyncClient) -> None:
    repo = FakeChatRepository()
    app.dependency_overrides[get_chat_repository] = lambda: repo

    created = await client.post("/chats", json={"title": "Level 2 slab"})
    assert created.status_code == 201
    body = created.json()
    assert body["title"] == "Level 2 slab"
    uuid.UUID(body["id"])

    default = await client.post("/chats", json={})
    assert default.json()["title"] == "New chat"

    listed = await client.get("/chats")
    assert listed.status_code == 200
    assert [c["title"] for c in listed.json()] == ["Level 2 slab", "New chat"]


async def test_title_too_long_is_422(app: FastAPI, client: AsyncClient) -> None:
    app.dependency_overrides[get_chat_repository] = FakeChatRepository
    r = await client.post("/chats", json={"title": "x" * 201})
    assert r.status_code == 422

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import FastAPI
from httpx import AsyncClient
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.memory import InMemorySaver

from site_api.agent.graph import thread, workflow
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

    async def delete(self, chat_id: uuid.UUID) -> bool:
        before = len(self.chats)
        self.chats = [c for c in self.chats if c.id != chat_id]
        return len(self.chats) < before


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


async def test_delete_chat_removes_it_and_its_messages(app: FastAPI, client: AsyncClient) -> None:
    repo = FakeChatRepository()
    app.dependency_overrides[get_chat_repository] = lambda: repo
    # The real graph, with an in-memory checkpointer standing in for Postgres.
    checkpointer = InMemorySaver()
    app.state.graph = workflow.compile(checkpointer=checkpointer)

    doomed = (await client.post("/chats", json={"title": "Doomed"})).json()["id"]
    kept = (await client.post("/chats", json={"title": "Kept"})).json()["id"]
    for chat_id in (doomed, kept):
        config = thread(chat_id)
        config["configurable"]["checkpoint_ns"] = ""
        await checkpointer.aput(config, empty_checkpoint(), {}, {})

    r = await client.delete(f"/chats/{doomed}")
    assert r.status_code == 204

    listed = await client.get("/chats")
    assert [c["title"] for c in listed.json()] == ["Kept"]
    assert await checkpointer.aget_tuple(thread(doomed)) is None
    assert await checkpointer.aget_tuple(thread(kept)) is not None


async def test_delete_missing_chat_is_404(app: FastAPI, client: AsyncClient) -> None:
    app.dependency_overrides[get_chat_repository] = FakeChatRepository
    r = await client.delete(f"/chats/{uuid.uuid4()}")
    assert r.status_code == 404

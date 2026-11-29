from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from site_api import titles
from site_api.agent import graph
from site_api.config import Settings
from site_api.db.models import Chat
from site_api.db.repositories import ChatRepository

CHAT_ID = uuid.UUID("4d6ee20c-9c1b-4ab6-9d8f-1a2b3c4d5e6f")


@pytest.fixture(autouse=True)
def no_langfuse(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keys in the environment or .env must not make these tests fetch prompts or send traces."""
    settings = Settings(_env_file=None, langfuse_public_key="", langfuse_secret_key="")
    monkeypatch.setattr(titles, "settings", settings)
    monkeypatch.setattr(graph, "settings", settings)


### clean


@pytest.mark.parametrize(
    ("reply", "title"),
    [
        ("Rebar order for level 3 slab", "Rebar order for level 3 slab"),
        ('"Rebar order for level 3 slab."', "Rebar order for level 3 slab"),
        ("  **Rebar order**  \n\nHere is why I chose it.", "Rebar order"),
        (
            "one two three four five six seven eight nine ten",
            "one two three four five six seven eight",
        ),
        ("", None),
        ('  ""  ', None),
    ],
)
def test_clean(reply: str, title: str | None) -> None:
    assert titles.clean(reply) == title


### generate


class FakeModel:
    """Stands in for the fast model: remembers what it was sent and replies with `reply`."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.sent: list[Any] = []

    async def ainvoke(self, messages: list[Any], config: Any = None) -> AIMessage:
        self.sent = messages
        return AIMessage(self.reply)


async def test_generate_sends_the_message_as_data_and_cleans_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = FakeModel('"Rebar delivery for level 3."')
    monkeypatch.setattr(titles, "model", lambda: model)

    title = await titles.generate("x" * 5000, callbacks=[])

    assert title == "Rebar delivery for level 3"
    system, message = model.sent
    assert system.content == titles.FALLBACK_PROMPT
    # Wrapped in tags, and only the start of a very long message.
    assert message.content == f"<message>\n{'x' * titles.MAX_MESSAGE_CHARS}\n</message>"


### name_chat


class FakeSessions:
    """Stands in for the session factory. The session it hands out is never used, because the
    repository is faked too."""

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[None]:
        yield None


def fake_repository(saved: list[tuple[uuid.UUID, str]], *, accepts: bool) -> Any:
    class FakeRepository:
        def __init__(self, session: Any) -> None:
            pass

        async def set_generated_title(self, chat_id: uuid.UUID, title: str) -> bool:
            saved.append((chat_id, title))
            return accepts

    return FakeRepository


async def test_name_chat_saves_and_returns_the_title(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[tuple[uuid.UUID, str]] = []

    async def generate(content: str, callbacks: list[Any]) -> str:
        return "Rebar delivery for level 3"

    monkeypatch.setattr(titles, "generate", generate)
    monkeypatch.setattr(titles, "sessions", FakeSessions())
    monkeypatch.setattr(titles, "ChatRepository", fake_repository(saved, accepts=True))

    assert await titles.name_chat(CHAT_ID, "When is the rebar due?") == "Rebar delivery for level 3"
    assert saved == [(CHAT_ID, "Rebar delivery for level 3")]


async def test_name_chat_returns_none_when_the_chat_already_has_a_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def generate(content: str, callbacks: list[Any]) -> str:
        return "Rebar delivery for level 3"

    monkeypatch.setattr(titles, "generate", generate)
    monkeypatch.setattr(titles, "sessions", FakeSessions())
    monkeypatch.setattr(titles, "ChatRepository", fake_repository([], accepts=False))

    assert await titles.name_chat(CHAT_ID, "When is the rebar due?") is None


async def test_name_chat_returns_none_when_the_model_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def generate(content: str, callbacks: list[Any]) -> str:
        raise RuntimeError("model is down")

    monkeypatch.setattr(titles, "generate", generate)

    assert await titles.name_chat(CHAT_ID, "When is the rebar due?") is None


async def test_name_chat_gives_up_on_a_slow_model(monkeypatch: pytest.MonkeyPatch) -> None:
    async def generate(content: str, callbacks: list[Any]) -> str:
        await asyncio.sleep(5)
        return "Too late"

    monkeypatch.setattr(titles, "generate", generate)
    monkeypatch.setattr(titles, "TIMEOUT", 0.01)

    assert await titles.name_chat(CHAT_ID, "When is the rebar due?") is None


### ChatRepository.set_generated_title


class FakeSession:
    def __init__(self, chat: Chat | None) -> None:
        self.chat = chat

    async def get(self, model: type[Chat], chat_id: uuid.UUID) -> Chat | None:
        return self.chat

    async def flush(self) -> None:
        pass


async def test_set_generated_title_names_a_new_chat() -> None:
    chat = Chat(id=CHAT_ID, title="New chat")
    assert await ChatRepository(FakeSession(chat)).set_generated_title(CHAT_ID, "Rebar order")  # type: ignore[arg-type]
    assert chat.title == "Rebar order"


async def test_set_generated_title_keeps_a_title_the_client_chose() -> None:
    chat = Chat(id=CHAT_ID, title="Level 2 slab")
    assert not await ChatRepository(FakeSession(chat)).set_generated_title(CHAT_ID, "Rebar order")  # type: ignore[arg-type]
    assert chat.title == "Level 2 slab"


async def test_set_generated_title_ignores_a_chat_that_does_not_exist() -> None:
    assert not await ChatRepository(FakeSession(None)).set_generated_title(CHAT_ID, "Rebar order")  # type: ignore[arg-type]


### graph.stream_message and graph.send_message


class FakeGraph:
    """A graph whose chat already holds `messages`, and whose turn does nothing: the agents
    aren't what these tests are about."""

    def __init__(self, messages: list[Any]) -> None:
        self.messages = messages

    async def aget_state(self, config: Any) -> SimpleNamespace:
        # A new chat has no saved state at all, as with the real checkpointer.
        return SimpleNamespace(values={"messages": self.messages} if self.messages else {})

    async def astream(self, turn: Any, config: Any, stream_mode: str) -> AsyncIterator[Any]:
        return
        yield

    async def ainvoke(self, turn: Any, config: Any) -> dict[str, Any]:
        return {"messages": [AIMessage("Thursday.", id="answer")]}


@pytest.fixture
def named(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, str]]:
    """Replaces name_chat with one that names every chat "Rebar delivery". Holds the calls."""
    calls: list[tuple[Any, str]] = []

    async def name_chat(chat_id: Any, content: str) -> str:
        calls.append((chat_id, content))
        return "Rebar delivery"

    monkeypatch.setattr(titles, "name_chat", name_chat)
    return calls


async def test_first_message_ends_with_a_title_event(named: list[tuple[Any, str]]) -> None:
    stream = graph.stream_message(FakeGraph([]), CHAT_ID, "When is the rebar due?")  # type: ignore[arg-type]
    assert [event async for event in stream] == [{"type": "title", "title": "Rebar delivery"}]
    assert named == [(CHAT_ID, "When is the rebar due?")]


async def test_later_messages_do_not_rename_the_chat(named: list[tuple[Any, str]]) -> None:
    earlier = [HumanMessage("When is the rebar due?"), AIMessage("Thursday.")]
    stream = graph.stream_message(FakeGraph(earlier), CHAT_ID, "And the mesh?")  # type: ignore[arg-type]
    assert [event async for event in stream] == []
    assert named == []


async def test_no_title_event_when_the_chat_could_not_be_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def name_chat(chat_id: Any, content: str) -> None:
        return None

    monkeypatch.setattr(titles, "name_chat", name_chat)
    stream = graph.stream_message(FakeGraph([]), CHAT_ID, "When is the rebar due?")  # type: ignore[arg-type]
    assert [event async for event in stream] == []


async def test_send_message_names_the_chat_without_waiting(
    named: list[tuple[Any, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def to_dict(message: Any, state: Any) -> dict[str, Any]:
        return {"role": "assistant", "content": message.content}

    monkeypatch.setattr(graph, "to_dict", to_dict)  # the real one looks photos and records up

    reply = await graph.send_message(FakeGraph([]), CHAT_ID, "When is the rebar due?")  # type: ignore[arg-type]
    assert reply["content"] == "Thursday."
    await asyncio.gather(*graph.naming)  # it runs alongside the turn; let it finish
    assert named == [(CHAT_ID, "When is the rebar due?")]

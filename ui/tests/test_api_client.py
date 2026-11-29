import httpx

from site_ui.api_client import ApiClient, ApiError, ChatSummary


def _client(handler) -> ApiClient:  # type: ignore[no-untyped-def]
    return ApiClient("http://api.test", transport=httpx.MockTransport(handler))


def test_list_chats_parses_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/chats"
        return httpx.Response(
            200,
            json=[
                {
                    "id": "4d6ee20c-9c1b-4ab6-9d8f-1a2b3c4d5e6f",
                    "title": "New chat",
                    "created_at": "2026-11-18T09:00:00Z",
                    "updated_at": "2026-11-18T09:05:00Z",
                }
            ],
        )

    chats = _client(handler).list_chats()
    assert len(chats) == 1
    assert isinstance(chats[0], ChatSummary)
    assert chats[0].title == "New chat"


def test_create_chat_posts_title() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/chats"
        assert request.read() == b'{"title":"Level 2 slab"}'
        return httpx.Response(
            201,
            json={
                "id": "4d6ee20c-9c1b-4ab6-9d8f-1a2b3c4d5e6f",
                "title": "Level 2 slab",
                "created_at": "2026-11-18T09:00:00Z",
                "updated_at": "2026-11-18T09:00:00Z",
            },
        )

    chat = _client(handler).create_chat("Level 2 slab")
    assert chat.title == "Level 2 slab"


def test_delete_chat_sends_delete() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.path == "/chats/abc"
        return httpx.Response(204)

    assert _client(handler).delete_chat("abc") is None


def test_delete_missing_chat_raises_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "Chat not found"})

    try:
        _client(handler).delete_chat("abc")
    except ApiError as exc:
        assert "404" in str(exc)
    else:
        raise AssertionError("expected ApiError")


def test_health_accepts_503_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"status": "degraded", "database": False, "pgvector": None})

    health = _client(handler).health()
    assert health.status == "degraded"
    assert health.database is False


def test_unreachable_api_raises_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    try:
        _client(handler).list_chats()
    except ApiError as exc:
        assert "unreachable" in str(exc)
    else:
        raise AssertionError("expected ApiError")


def test_stream_message_yields_events() -> None:
    body = (
        b'data: {"type": "tool_call", "name": "search_photos", "args": {"query": "pipes"}}\n\n'
        b'data: {"type": "tool_result", "name": "search_photos", "found": 2}\n\n'
        b'data: {"type": "final_answer", "message": {"role": "assistant", "content": "Two."}}\n\n'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/chats/abc/messages/stream"
        assert request.read() == b'{"content":"any pipes?"}'
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    events = list(_client(handler).stream_message("abc", "any pipes?"))
    assert [event["type"] for event in events] == ["tool_call", "tool_result", "final_answer"]
    assert events[0]["args"] == {"query": "pipes"}
    assert events[2]["message"]["content"] == "Two."

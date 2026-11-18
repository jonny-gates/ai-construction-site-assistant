from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient

from site_api.db.session import get_session


class FakeResult:
    def __init__(self, value: Any) -> None:
        self._value = value

    def scalar(self) -> Any:
        return self._value


class FakeSession:
    """Answers the two queries /health runs."""

    def __init__(self, pgvector: str | None = "0.8.0", fail: bool = False) -> None:
        self._pgvector = pgvector
        self._fail = fail

    async def execute(self, statement: Any) -> FakeResult:
        if self._fail:
            raise ConnectionError("db down")
        if "pg_extension" in str(statement):
            return FakeResult(self._pgvector)
        return FakeResult(1)


def override_session(app: FastAPI, session: FakeSession) -> None:
    async def _get_session() -> Any:
        yield session

    app.dependency_overrides[get_session] = _get_session


async def test_health_ok(app: FastAPI, client: AsyncClient) -> None:
    override_session(app, FakeSession())
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": True, "pgvector": "0.8.0"}


async def test_health_missing_pgvector_is_503(app: FastAPI, client: AsyncClient) -> None:
    override_session(app, FakeSession(pgvector=None))
    r = await client.get("/health")
    assert r.status_code == 503
    assert r.json()["pgvector"] is None


async def test_health_db_down_is_503(app: FastAPI, client: AsyncClient) -> None:
    override_session(app, FakeSession(fail=True))
    r = await client.get("/health")
    assert r.status_code == 503
    assert r.json()["database"] is False


async def test_openapi_docs_load(client: AsyncClient) -> None:
    r = await client.get("/docs")
    assert r.status_code == 200
    schema = (await client.get("/openapi.json")).json()
    assert "/health" in schema["paths"]
    assert "/chats" in schema["paths"]

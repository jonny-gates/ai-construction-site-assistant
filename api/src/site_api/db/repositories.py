from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from site_api.db.models import Chat


@dataclass(frozen=True)
class DatabaseStatus:
    database: bool
    pgvector: str | None

    @property
    def ok(self) -> bool:
        return self.database and self.pgvector is not None


async def check_database(session: AsyncSession) -> DatabaseStatus:
    """Liveness check used by /health: can we query, and is pgvector installed?"""
    ping = (await session.execute(text("SELECT 1"))).scalar()
    version = (
        await session.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
    ).scalar()
    return DatabaseStatus(database=ping == 1, pgvector=version)


class ChatRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_active(self) -> Sequence[Chat]:
        stmt = select(Chat).where(Chat.archived_at.is_(None)).order_by(Chat.updated_at.desc())
        return (await self._session.execute(stmt)).scalars().all()

    async def create(self, title: str | None = None) -> Chat:
        chat = Chat(title=title or "New chat")
        self._session.add(chat)
        await self._session.flush()
        await self._session.refresh(chat)
        return chat

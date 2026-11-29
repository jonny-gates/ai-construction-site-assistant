from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from site_api.db.models import DEFAULT_CHAT_TITLE, Chat, Record, RecordType, Task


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
        chat = Chat(title=title or DEFAULT_CHAT_TITLE)
        self._session.add(chat)
        await self._session.flush()
        await self._session.refresh(chat)
        return chat

    async def set_generated_title(self, chat_id: uuid.UUID, title: str) -> bool:
        """Name a chat that hasn't got a name yet. Returns False, and changes nothing, if there
        is no such chat or it already has one: a title the client chose is never replaced."""
        chat = await self._session.get(Chat, chat_id)
        if chat is None or chat.title != DEFAULT_CHAT_TITLE:
            return False
        chat.title = title
        await self._session.flush()
        return True

    async def delete(self, chat_id: uuid.UUID) -> bool:
        """Delete the chat (its media rows go with it, by cascade); returns False if there is
        no such chat. Its messages are in the checkpointer, so the caller clears those too."""
        chat = await self._session.get(Chat, chat_id)
        if chat is None:
            return False
        await self._session.delete(chat)
        await self._session.flush()
        return True


class TaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_all(self) -> Sequence[Task]:
        """Open tasks first, soonest due first, undated ones last."""
        stmt = select(Task).order_by(
            Task.completed, Task.due_at.asc().nulls_last(), Task.created_at
        )
        return (await self._session.execute(stmt)).scalars().all()

    async def create(self, description: str, due_at: datetime | None = None) -> Task:
        task = Task(description=description, due_at=due_at)
        self._session.add(task)
        await self._session.flush()
        await self._session.refresh(task)
        return task

    async def update(self, task_id: uuid.UUID, changes: Mapping[str, Any]) -> Task | None:
        """Set the given fields; returns None if there is no such task."""
        task = await self._session.get(Task, task_id)
        if task is None:
            return None
        for field, value in changes.items():
            setattr(task, field, value)
        await self._session.flush()
        return task


class RecordRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_all(self) -> Sequence[Record]:
        """Newest first: by the day it happened, then by when it was logged."""
        stmt = select(Record).order_by(Record.date.desc(), Record.created_at.desc())
        return (await self._session.execute(stmt)).scalars().all()

    async def get_many(self, ids: Sequence[uuid.UUID]) -> Sequence[Record]:
        """The records with these ids, in no particular order. An id with no record is skipped."""
        stmt = select(Record).where(Record.id.in_(ids))
        return (await self._session.execute(stmt)).scalars().all()

    async def create(
        self,
        *,
        date: dt.date,
        type: RecordType,
        short_description: str,
        description: str | None = None,
        meta_data: Mapping[str, Any] | None = None,
        photo_ids: Sequence[int] = (),
    ) -> Record:
        record = Record(
            date=date,
            type=type,
            short_description=short_description,
            description=description,
            meta_data=dict(meta_data or {}),
            photo_ids=list(photo_ids),
        )
        self._session.add(record)
        await self._session.flush()
        await self._session.refresh(record)
        return record

    async def update(self, record_id: uuid.UUID, changes: Mapping[str, Any]) -> Record | None:
        """Set the given fields; returns None if there is no such record.

        meta_data and photo_ids are each replaced as a whole, not merged.
        """
        record = await self._session.get(Record, record_id)
        if record is None:
            return None
        for field, value in changes.items():
            setattr(record, field, value)
        await self._session.flush()
        return record

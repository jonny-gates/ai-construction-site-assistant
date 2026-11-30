"""SQLAlchemy models for the app tables.

Chat messages aren't stored here: LangGraph's checkpointer keeps them, under the chat's id, in
its own tables (checkpoints, checkpoint_blobs, checkpoint_writes, checkpoint_migrations).
Alembic ignores those in migrations/env.py.
"""

from __future__ import annotations

import datetime as dt
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from site_api.config import get_settings

EMBEDDING_DIM = get_settings().embedding_dim

# What a chat is called until it gets a name: one the client passes when it creates the chat, or
# the one generated from its first message (see titles.py).
DEFAULT_CHAT_TITLE = "New chat"


class Base(DeclarativeBase):
    pass


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(Text, nullable=False, default=DEFAULT_CHAT_TITLE)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_chats_updated_at", "updated_at"),)


class Media(Base):
    """A photo or voice note. Files live on the media volume; the row stores the key."""

    __tablename__ = "media"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    chat_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chats.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # photo | audio
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    # EXIF date taken, or upload time if missing.
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    visible_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIM), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_media_chat_id", "chat_id"),
        Index("ix_media_taken_at", "taken_at"),
    )


class RecordType(StrEnum):
    """What a site record logs. Stored as text; a CHECK constraint keeps values to this list."""

    PROGRESS = "progress"
    DELAY = "delay"
    SAFETY = "safety"
    PEOPLE_HOURS = "people_hours"
    EQUIPMENT = "equipment"
    MATERIALS = "materials"
    NOTE = "note"


class Record(Base):
    """An entry in the site log: something that happened on site."""

    __tablename__ = "records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # The day it happened. Separate from created_at (when it was logged) so entries can be
    # backdated. Annotated as dt.date because a bare `date` would clash with the attribute name.
    date: Mapped[dt.date] = mapped_column(Date, nullable=False, server_default=func.current_date())
    type: Mapped[str] = mapped_column(Text, nullable=False)
    short_description: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Free-form extra detail, e.g. {"quantity": 12, "unit": "m3"} for progress. Named meta_data
    # because SQLAlchemy reserves `metadata` on models.
    meta_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    # The library photos attached as evidence, as construction_photos ids. Not a foreign key:
    # that table is built by a notebook, outside these models and Alembic.
    photo_ids: Mapped[list[int]] = mapped_column(
        ARRAY(BigInteger), nullable=False, default=list, server_default=text("'{}'::bigint[]")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "type IN ({})".format(", ".join(f"'{t}'" for t in RecordType)),
            name="ck_records_type",
        ),
        Index("ix_records_date", "date"),
    )


class Task(Base):
    """A to-do item."""

    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # server_default too, so rows inserted outside the ORM still get a value.
    completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

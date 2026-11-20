import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChatCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ChatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class HealthOut(BaseModel):
    status: str
    database: bool
    pgvector: str | None = None


class ChatMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ReplyRequest(BaseModel):
    messages: list[ChatMessage]


class Photo(BaseModel):
    id: int
    image_file: str
    description: str
    relevance: float


class ReplyOut(BaseModel):
    answer: str
    photos: list[Photo]

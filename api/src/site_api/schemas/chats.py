import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from site_api.schemas.records import RecordOut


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


class MessageIn(BaseModel):
    content: str
    # Photos attached to the message, already uploaded with POST /photos.
    photo_ids: list[int] = []


class Photo(BaseModel):
    id: int
    image_file: str
    description: str


class MessageOut(BaseModel):
    role: str  # "user" or "assistant"
    content: str
    photos: list[Photo] = []
    # The site records an assistant answer is about, as they are now.
    records: list[RecordOut] = []
    # The Langfuse trace that produced an assistant answer. The UI sends it back with feedback.
    trace_id: str | None = None


class FeedbackIn(BaseModel):
    trace_id: str
    positive: bool  # thumbs up or thumbs down
    comment: str | None = None

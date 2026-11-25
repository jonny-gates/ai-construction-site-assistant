import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskCreate(BaseModel):
    description: str = Field(min_length=1, max_length=2000)
    due_at: datetime | None = None


class TaskUpdate(BaseModel):
    """Only the fields sent are changed. Send `"due_at": null` to clear the due date."""

    description: str | None = Field(default=None, min_length=1, max_length=2000)
    completed: bool | None = None
    due_at: datetime | None = None

    @model_validator(mode="after")
    def _required_fields_not_null(self) -> Self:
        for name in ("description", "completed"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    description: str
    completed: bool
    due_at: datetime | None = None
    created_at: datetime

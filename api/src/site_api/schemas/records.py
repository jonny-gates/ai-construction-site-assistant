# `datetime as dt` because a field named `date` typed as a bare `date` confuses Pydantic.
import datetime as dt
import uuid
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from site_api.db.models import RecordType


class RecordCreate(BaseModel):
    type: RecordType
    short_description: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    # Defaults to today; send an earlier date to backdate.
    date: dt.date = Field(default_factory=dt.date.today)
    meta_data: dict[str, Any] = Field(default_factory=dict)
    # Library photos attached as evidence, by their id (see POST /photos).
    photo_ids: list[int] = Field(default_factory=list)


class RecordUpdate(BaseModel):
    """Only the fields sent are changed. Send `"description": null` to clear the description.

    meta_data and photo_ids are each replaced as a whole, so send everything you want to keep.
    """

    type: RecordType | None = None
    short_description: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    date: dt.date | None = None
    meta_data: dict[str, Any] | None = None
    photo_ids: list[int] | None = None

    @model_validator(mode="after")
    def _required_fields_not_null(self) -> Self:
        for name in ("type", "short_description", "date", "meta_data", "photo_ids"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class RecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    date: dt.date
    type: RecordType
    short_description: str
    description: str | None = None
    meta_data: dict[str, Any]
    photo_ids: list[int]
    created_at: dt.datetime

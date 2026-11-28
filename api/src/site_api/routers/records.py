from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from site_api.db.repositories import RecordRepository
from site_api.db.session import get_session
from site_api.schemas.records import RecordCreate, RecordOut, RecordUpdate

router = APIRouter(prefix="/records", tags=["records"])


def get_record_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RecordRepository:
    return RecordRepository(session)


RecordRepo = Annotated[RecordRepository, Depends(get_record_repository)]


@router.get("", response_model=list[RecordOut])
async def list_records(repo: RecordRepo) -> list[RecordOut]:
    return [RecordOut.model_validate(record) for record in await repo.list_all()]


@router.post("", response_model=RecordOut, status_code=status.HTTP_201_CREATED)
async def create_record(body: RecordCreate, repo: RecordRepo) -> RecordOut:
    record = await repo.create(
        date=body.date,
        type=body.type,
        short_description=body.short_description,
        description=body.description,
        meta_data=body.meta_data,
        photo_ids=body.photo_ids,
    )
    return RecordOut.model_validate(record)


@router.patch("/{record_id}", response_model=RecordOut)
async def update_record(record_id: uuid.UUID, body: RecordUpdate, repo: RecordRepo) -> RecordOut:
    record = await repo.update(record_id, body.model_dump(exclude_unset=True))
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")
    return RecordOut.model_validate(record)

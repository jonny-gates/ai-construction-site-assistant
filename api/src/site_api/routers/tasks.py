from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from site_api.db.repositories import TaskRepository
from site_api.db.session import get_session
from site_api.schemas.tasks import TaskCreate, TaskOut, TaskUpdate

router = APIRouter(prefix="/tasks", tags=["tasks"])


def get_task_repository(session: Annotated[AsyncSession, Depends(get_session)]) -> TaskRepository:
    return TaskRepository(session)


TaskRepo = Annotated[TaskRepository, Depends(get_task_repository)]


@router.get("", response_model=list[TaskOut])
async def list_tasks(repo: TaskRepo) -> list[TaskOut]:
    return [TaskOut.model_validate(task) for task in await repo.list_all()]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(body: TaskCreate, repo: TaskRepo) -> TaskOut:
    return TaskOut.model_validate(await repo.create(body.description, body.due_at))


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(task_id: uuid.UUID, body: TaskUpdate, repo: TaskRepo) -> TaskOut:
    task = await repo.update(task_id, body.model_dump(exclude_unset=True))
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return TaskOut.model_validate(task)

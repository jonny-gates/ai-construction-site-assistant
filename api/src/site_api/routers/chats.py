from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from site_api import assistant
from site_api.db.repositories import ChatRepository
from site_api.db.session import get_session
from site_api.schemas.chats import ChatCreate, ChatOut, ReplyOut, ReplyRequest

router = APIRouter(prefix="/chats", tags=["chats"])


def get_chat_repository(session: Annotated[AsyncSession, Depends(get_session)]) -> ChatRepository:
    return ChatRepository(session)


ChatRepo = Annotated[ChatRepository, Depends(get_chat_repository)]


@router.get("", response_model=list[ChatOut])
async def list_chats(repo: ChatRepo) -> list[ChatOut]:
    return [ChatOut.model_validate(chat) for chat in await repo.list_active()]


@router.post("", response_model=ChatOut, status_code=status.HTTP_201_CREATED)
async def create_chat(body: ChatCreate, repo: ChatRepo) -> ChatOut:
    return ChatOut.model_validate(await repo.create(body.title))


# A plain `def`, not `async def`: FastAPI runs it in a thread, so the blocking OpenAI, Postgres
# and Cohere calls don't hold up other requests. Stateless: the UI sends the whole conversation.
@router.post("/reply", response_model=ReplyOut)
def reply(body: ReplyRequest) -> ReplyOut:
    messages = [message.model_dump() for message in body.messages]
    return ReplyOut.model_validate(assistant.reply(messages))

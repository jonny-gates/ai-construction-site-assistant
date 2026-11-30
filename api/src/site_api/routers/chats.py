from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from site_api.agent import graph as agent
from site_api.db.repositories import ChatRepository
from site_api.db.session import get_session
from site_api.schemas.chats import ChatCreate, ChatOut, MessageIn, MessageOut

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


# Deletes for good: the chat, its media rows and its messages. Site records and tasks the chat
# created aren't tied to it, so they stay. The row goes first: if clearing the messages fails,
# the request errors and the row's delete is rolled back, so the chat is still listed.
@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(chat_id: uuid.UUID, repo: ChatRepo, request: Request) -> None:
    if not await repo.delete(chat_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat not found")
    await agent.delete_messages(request.app.state.graph, chat_id)


# A chat's messages live in the LangGraph checkpointer under the chat's id, not in our own tables.
@router.get("/{chat_id}/messages", response_model=list[MessageOut])
async def list_messages(chat_id: uuid.UUID, request: Request) -> list[MessageOut]:
    messages = await agent.get_messages(request.app.state.graph, chat_id)
    return [MessageOut.model_validate(message) for message in messages]


@router.post("/{chat_id}/messages", response_model=MessageOut)
async def send_message(chat_id: uuid.UUID, body: MessageIn, request: Request) -> MessageOut:
    reply = await agent.send_message(request.app.state.graph, chat_id, body.content, body.photo_ids)
    return MessageOut.model_validate(reply)


# The same turn as above, but sent back as it happens: one `data: {json}` line per agent step
# (Server-Sent Events format), ending with a `final_answer` event. A chat's first turn has a
# `title` event after that, carrying the name the chat was given.
@router.post("/{chat_id}/messages/stream")
async def stream_message(
    chat_id: uuid.UUID, body: MessageIn, request: Request
) -> StreamingResponse:
    async def events() -> AsyncIterator[str]:
        try:
            async for event in agent.stream_message(
                request.app.state.graph, chat_id, body.content, body.photo_ids
            ):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as exc:  # the 200 has already gone out, so report the error in the stream
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")

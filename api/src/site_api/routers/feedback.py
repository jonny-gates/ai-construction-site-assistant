from __future__ import annotations

from fastapi import APIRouter

from site_api.llm import tracing
from site_api.schemas.chats import FeedbackIn

router = APIRouter(prefix="/feedback", tags=["feedback"])


# The user's thumbs up/down on an answer. The UI sends it once for the thumb and again, in full,
# if a comment follows.
@router.post("")
async def create_feedback(body: FeedbackIn) -> None:
    tracing.record_feedback(body.trace_id, body.positive, body.comment)

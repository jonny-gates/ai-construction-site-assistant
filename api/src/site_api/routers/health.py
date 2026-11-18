from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from site_api.db.repositories import check_database
from site_api.db.session import get_session
from site_api.schemas.chats import HealthOut

log = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut, responses={503: {"model": HealthOut}})
async def health(
    session: Annotated[AsyncSession, Depends(get_session)], response: Response
) -> HealthOut:
    try:
        db = await check_database(session)
    except Exception:
        log.exception("health check failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthOut(status="degraded", database=False, pgvector=None)

    if not db.ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthOut(
        status="ok" if db.ok else "degraded", database=db.database, pgvector=db.pgvector
    )

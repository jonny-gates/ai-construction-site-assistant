"""FastAPI app and lifespan: DB pool, LangGraph checkpointer, Langfuse."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from site_api.config import get_settings
from site_api.db.session import make_engine, make_session_factory
from site_api.llm.tracing import init_langfuse
from site_api.routers import chats, health

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    langfuse = init_langfuse(settings)

    # The checkpointer owns its own tables; setup() is idempotent.
    async with AsyncPostgresSaver.from_conn_string(settings.psycopg_dsn) as checkpointer:
        await checkpointer.setup()
        app.state.checkpointer = checkpointer
        log.info("api ready")
        yield

    if langfuse is not None:
        langfuse.flush()
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Construction Site AI Assistant",
        version="0.1.0",
        description="The only door to data and models. The UI talks to nothing else.",
        lifespan=lifespan,
    )
    app.include_router(health.router)
    app.include_router(chats.router)
    return app


app = create_app()

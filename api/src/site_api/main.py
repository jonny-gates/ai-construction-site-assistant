"""FastAPI app and lifespan: DB pool, LangGraph checkpointer, Langfuse."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from site_api.agent.graph import workflow
from site_api.config import get_settings
from site_api.db.session import make_engine, make_session_factory
from site_api.llm.tracing import init_langfuse
from site_api.routers import chats, feedback, health, photos, records, tasks

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # Langfuse first, so everything that runs after this point is traced.
    langfuse = init_langfuse(settings)
    engine = make_engine(settings.database_url)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)

    # The checkpointer owns its own tables; setup() is idempotent. It stores every chat's
    # messages, so the graph is compiled with it once here and shared by all requests.
    async with AsyncPostgresSaver.from_conn_string(settings.psycopg_dsn) as checkpointer:
        await checkpointer.setup()
        app.state.graph = workflow.compile(checkpointer=checkpointer)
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
    app.include_router(feedback.router)
    app.include_router(tasks.router)
    app.include_router(records.router)
    # Before the mount below: both are at /photos, and the first match wins. The router takes
    # the upload (POST /photos); everything else falls through to the files.
    app.include_router(photos.router)
    # Site photos, e.g. /photos/B1080_Stairs/55_3618294009.jpg, read from the photos Docker
    # volume (filled by `make seed`, added to by uploads). check_dir=False because the tests
    # build the app on machines without that folder.
    app.mount(
        "/photos",
        StaticFiles(directory=get_settings().photos_dir, check_dir=False),
        name="photos",
    )
    return app


app = create_app()

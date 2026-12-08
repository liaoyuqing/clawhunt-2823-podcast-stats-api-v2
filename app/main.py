"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import AUTH_MODE_DEV, load_settings
from .routers import podcast_stats

logger = logging.getLogger("podcast_stats")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Fail closed: production without a gateway secret never starts. Dev mode is
    # explicitly announced so a relaxed deployment cannot pass unnoticed.
    settings = load_settings()
    if settings.auth_mode == AUTH_MODE_DEV:
        logger.warning(
            "PODCAST_AUTH_MODE=dev: bare identity headers are accepted for local "
            "integration only; production must use signed gateway headers"
        )
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Podcast content dashboard statistics",
        version="1.0.0",
        description=(
            "Read-only statistics for the podcast content dashboard: period "
            "overview, episode ranking and per-episode detail."
        ),
        lifespan=lifespan,
    )
    app.include_router(podcast_stats.router)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict:
        return {"status": "ok"}

    return app


app = create_app()

"""Application factory with lifespan (M3), handlers in one place (T4), versioned API (M7)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import router as api_v1
from app.core.container import Container
from app.core.errors import RequestIdMiddleware, register_exception_handlers
from app.core.logging import setup_logging
from app.core.settings import Settings, get_settings
from app.schemas.common import ErrorResponse

logger = logging.getLogger("app")


async def _cleanup_loop(container: Container) -> None:
    while True:
        await asyncio.sleep(container.settings.pending_cleanup_interval_seconds)
        try:
            drafts, tokens = await container.auth.cleanup()
            logger.info("cleanup", extra={"pending_deleted": drafts, "refresh_deleted": tokens})
        except Exception:
            logger.exception("cleanup_failed")


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.container = container or Container(settings)
        task = None
        if settings.environment != "test":
            task = asyncio.create_task(_cleanup_loop(app.state.container))
        logger.info("startup", extra={"llm_provider": settings.llm_provider, "llm_model": settings.llm_model})
        yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await app.state.container.close()

    app = FastAPI(
        title=settings.app_name,
        version="2.0.0",
        lifespan=lifespan,
        responses={422: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(RequestIdMiddleware)
    register_exception_handlers(app)
    app.include_router(api_v1)

    @app.get("/health", tags=["Health"], summary="Проверка живости и БД")
    async def health() -> JSONResponse:
        try:
            async with app.state.container.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            db = "ok"
        except Exception:
            db = "error"
        body = {"status": "ok" if db == "ok" else "degraded", "db": db, "llm_provider": settings.llm_provider}
        return JSONResponse(body, status_code=200 if db == "ok" else 503)

    return app


def __getattr__(name: str) -> FastAPI:  # lazy `app.main:app` for uvicorn, settings read at startup, not import
    if name == "app":
        return create_app()
    raise AttributeError(name)

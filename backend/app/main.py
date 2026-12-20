"""FastAPI application factory for Talentra backend."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.database.session import DatabaseManager, get_db_manager


def create_app(
    settings: Settings | None = None,
    db_manager: DatabaseManager | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application.

    IMPORTANT:
    - Does NOT call Base.metadata.create_all().
    - Does NOT run Alembic migrations on startup.
    """
    cfg = settings or get_settings()
    configure_logging(level=cfg.log_level, log_format=cfg.log_format)

    manager = db_manager or get_db_manager()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            manager.dispose()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        debug=cfg.debug,
        lifespan=lifespan,
        docs_url="/docs" if cfg.app_env != "production" else None,
        redoc_url="/redoc" if cfg.app_env != "production" else None,
        openapi_url="/openapi.json" if cfg.app_env != "production" else None,
    )

    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    # Wire dependency overrides only when explicit test/custom instances are passed.
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: cfg
    if db_manager is not None:
        app.dependency_overrides[get_db_manager] = lambda: manager

    app.include_router(api_router, prefix=cfg.api_v1_prefix)
    return app


app = create_app()

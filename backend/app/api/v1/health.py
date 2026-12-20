"""Liveness and readiness endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.config import Settings, get_settings
from app.database.session import DatabaseManager, get_db_manager
from app.schemas.common import ComponentStatus, HealthResponse, ReadinessResponse

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", response_model=HealthResponse)
def liveness(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Process liveness probe; does not touch the database."""
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )


@router.get("/ready", response_model=ReadinessResponse)
def readiness(
    response: Response,
    db_manager: Annotated[DatabaseManager, Depends(get_db_manager)],
) -> ReadinessResponse:
    """Service readiness probe running a read-only SELECT 1 against the database."""
    db_health = db_manager.check_readiness()
    checks = {
        "database": ComponentStatus(
            status="ok" if db_health.ok else "error",
            latency_ms=db_health.latency_ms,
            error=db_health.error,
        )
    }
    if not db_health.ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="not_ready", checks=checks)
    return ReadinessResponse(status="ready", checks=checks)

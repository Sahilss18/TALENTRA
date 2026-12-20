"""Self-service registered device endpoints (`/api/v1/devices`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.database.session import get_db
from app.schemas.auth import AuthPrincipal
from app.schemas.common import PageMeta, PageResponse
from app.schemas.licensing import (
    DeviceResponse,
    DeviceRevokeRequest,
    DeviceRevokeResponse,
)
from app.services import licensing_service

router = APIRouter(prefix="/devices", tags=["Devices"])


@router.get("", response_model=PageResponse[DeviceResponse])
def list_my_devices(
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
    include_revoked: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[DeviceResponse]:
    items, total = licensing_service.list_devices(
        db,
        user_account_id=principal.user_id,
        include_revoked=include_revoked,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[DeviceResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.post("/{device_id}/revoke", response_model=DeviceRevokeResponse)
def revoke_my_device(
    device_id: int,
    payload: DeviceRevokeRequest,
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> DeviceRevokeResponse:
    """Revoke one of the caller's own devices (returns 404 for other users' devices)."""
    device, sessions_revoked = licensing_service.revoke_device(
        db,
        device_id,
        actor_user_id=principal.user_id,
        reason_code=payload.reason_code,
        enforce_owner_id=principal.user_id,
    )
    return DeviceRevokeResponse(
        device=DeviceResponse.model_validate(device),
        sessions_revoked=sessions_revoked,
    )

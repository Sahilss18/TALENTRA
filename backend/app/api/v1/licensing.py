"""Global-admin licensing management endpoints (`/api/v1/admin/licences`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_global_permissions
from app.core.permissions import PERM_LICENCE_MANAGE, PERM_LICENCE_READ
from app.database.session import get_db
from app.schemas.auth import AuthPrincipal
from app.schemas.common import PageMeta, PageResponse
from app.schemas.licensing import (
    LicenceCreateRequest,
    LicenceResponse,
    LicenceStatusUpdateRequest,
    LicenceUpdateRequest,
    LicenceUsageResponse,
    LicenceValidationResponse,
    SeatAllocateRequest,
    SeatAllocationResponse,
    SeatReleaseRequest,
)
from app.services import licensing_service

router = APIRouter(prefix="/admin/licences", tags=["Licensing Administration"])


@router.get("", response_model=PageResponse[LicenceResponse])
def list_licences(
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_READ))],
    db: Annotated[Session, Depends(get_db)],
    licence_status: Annotated[str | None, Query(alias="status", max_length=30)] = None,
    subscription_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[LicenceResponse]:
    items, total = licensing_service.list_licences(
        db,
        status=licence_status,
        subscription_id=subscription_id,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[LicenceResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.post("", response_model=LicenceResponse, status_code=status.HTTP_201_CREATED)
def create_licence(
    payload: LicenceCreateRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> LicenceResponse:
    licence = licensing_service.create_licence(
        db,
        subscription_id=payload.subscription_id,
        max_users=payload.max_users,
        max_devices_per_user=payload.max_devices_per_user,
        status=payload.status,
        actor_user_id=principal.user_id,
    )
    return LicenceResponse.model_validate(licence)


@router.get("/validate/user/{user_id}", response_model=LicenceValidationResponse)
def validate_user_licence(
    user_id: int,
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> LicenceValidationResponse:
    return LicenceValidationResponse(**licensing_service.validate_user_licence(db, user_id))


@router.get("/{licence_id}", response_model=LicenceResponse)
def get_licence(
    licence_id: int,
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> LicenceResponse:
    return LicenceResponse.model_validate(licensing_service.get_licence_or_404(db, licence_id))


@router.patch("/{licence_id}", response_model=LicenceResponse)
def update_licence(
    licence_id: int,
    payload: LicenceUpdateRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> LicenceResponse:
    licence = licensing_service.update_licence(
        db,
        licence_id,
        max_users=payload.max_users,
        max_devices_per_user=payload.max_devices_per_user,
        actor_user_id=principal.user_id,
    )
    return LicenceResponse.model_validate(licence)


@router.patch("/{licence_id}/status", response_model=LicenceResponse)
def update_licence_status(
    licence_id: int,
    payload: LicenceStatusUpdateRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> LicenceResponse:
    licence = licensing_service.transition_licence_status(
        db,
        licence_id,
        status=payload.status,
        actor_user_id=principal.user_id,
        reason_code=payload.reason_code,
    )
    return LicenceResponse.model_validate(licence)


@router.get("/{licence_id}/usage", response_model=LicenceUsageResponse)
def get_licence_usage(
    licence_id: int,
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> LicenceUsageResponse:
    return LicenceUsageResponse(**licensing_service.get_licence_usage(db, licence_id))


@router.post(
    "/{licence_id}/seats",
    response_model=SeatAllocationResponse,
    status_code=status.HTTP_201_CREATED,
)
def allocate_seat(
    licence_id: int,
    payload: SeatAllocateRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> SeatAllocationResponse:
    seat = licensing_service.allocate_seat(
        db,
        licence_id,
        user_account_id=payload.user_account_id,
        actor_user_id=principal.user_id,
    )
    return SeatAllocationResponse.model_validate(seat)


@router.post("/{licence_id}/seats/release", response_model=SeatAllocationResponse)
def release_seat(
    licence_id: int,
    payload: SeatReleaseRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_LICENCE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> SeatAllocationResponse:
    seat = licensing_service.release_seat(
        db,
        licence_id,
        user_account_id=payload.user_account_id,
        actor_user_id=principal.user_id,
        reason_code=payload.reason_code,
    )
    return SeatAllocationResponse.model_validate(seat)

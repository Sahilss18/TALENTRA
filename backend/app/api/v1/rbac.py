"""Global RBAC role & permission administration APIs (`/api/v1/admin/rbac`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_global_permissions
from app.core.permissions import PERM_ROLE_ASSIGN, PERM_ROLE_MANAGE, PERM_ROLE_READ
from app.database.session import get_db
from app.schemas.auth import AuthPrincipal
from app.schemas.common import PageMeta, PageResponse
from app.schemas.rbac import (
    PermissionResponse,
    RoleCreateRequest,
    RoleDetailResponse,
    RolePermissionAssignRequest,
    RoleResponse,
    RoleUpdateRequest,
    UserEffectiveRolesResponse,
    UserRoleAssignRequest,
    UserRoleResponse,
)
from app.services import rbac_admin_service as svc

router = APIRouter(prefix="/admin/rbac", tags=["RBAC Administration"])


@router.get("/permissions", response_model=list[PermissionResponse])
def list_permissions(
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> list[PermissionResponse]:
    return [PermissionResponse(**p) for p in svc.list_permissions(db)]


@router.get("/roles", response_model=PageResponse[RoleResponse])
def list_roles(
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_READ))],
    db: Annotated[Session, Depends(get_db)],
    is_system_role: Annotated[bool | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[RoleResponse]:
    items, total = svc.list_roles(db, is_system_role=is_system_role, limit=limit, offset=offset)
    return PageResponse(
        items=[RoleResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.get("/roles/{role_id}", response_model=RoleDetailResponse)
def get_role(
    role_id: int,
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> RoleDetailResponse:
    return RoleDetailResponse(**svc.get_role_detail(db, role_id))


@router.post("/roles", response_model=RoleResponse, status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreateRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> RoleResponse:
    role = svc.create_custom_role(
        db,
        code=payload.code,
        name=payload.name,
        actor_user_id=principal.user_id,
    )
    return RoleResponse.model_validate(role)


@router.patch("/roles/{role_id}", response_model=RoleResponse)
def update_role(
    role_id: int,
    payload: RoleUpdateRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> RoleResponse:
    role = svc.update_custom_role(
        db,
        role_id,
        name=payload.name,
        actor_user_id=principal.user_id,
    )
    return RoleResponse.model_validate(role)


@router.get("/roles/{role_id}/permissions", response_model=list[PermissionResponse])
def list_role_permissions(
    role_id: int,
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> list[PermissionResponse]:
    return [PermissionResponse(**p) for p in svc.list_role_permissions(db, role_id)]


@router.post(
    "/roles/{role_id}/permissions",
    response_model=PermissionResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_permission(
    role_id: int,
    payload: RolePermissionAssignRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> PermissionResponse:
    perm = svc.assign_permission_to_role(
        db,
        role_id,
        permission_code=payload.permission_code,
        actor_user_id=principal.user_id,
    )
    return PermissionResponse(**perm)


@router.delete(
    "/roles/{role_id}/permissions/{permission_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_permission(
    role_id: int,
    permission_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    svc.remove_permission_from_role(
        db,
        role_id,
        permission_id,
        actor_user_id=principal.user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/users/{user_id}/roles", response_model=UserEffectiveRolesResponse)
def list_user_roles(
    user_id: int,
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_READ))],
    db: Annotated[Session, Depends(get_db)],
    organisation_id: Annotated[int | None, Query(gt=0)] = None,
) -> UserEffectiveRolesResponse:
    return UserEffectiveRolesResponse(
        **svc.list_user_effective_roles(db, user_id, organisation_id=organisation_id)
    )


@router.post(
    "/users/{user_id}/roles",
    response_model=UserRoleResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_user_role(
    user_id: int,
    payload: UserRoleAssignRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_ASSIGN))],
    db: Annotated[Session, Depends(get_db)],
) -> UserRoleResponse:
    row = svc.assign_role_to_user(
        db,
        target_user_id=user_id,
        role_code=payload.role_code,
        organisation_id=payload.organisation_id,
        actor_user_id=principal.user_id,
        actor_is_global=True,
    )
    return UserRoleResponse(**row)


@router.delete(
    "/users/{user_id}/roles/{user_role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_user_role(
    user_id: int,
    user_role_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_ROLE_ASSIGN))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    svc.revoke_role_from_user(
        db,
        target_user_id=user_id,
        user_role_id=user_role_id,
        organisation_id=None,
        actor_user_id=principal.user_id,
        actor_is_global=True,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)

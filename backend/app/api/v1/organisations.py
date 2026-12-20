"""Organisation membership, org-scoped roles, and invitation endpoints (`/api/v1/organisations`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal, require_permissions
from app.core.config import Settings, get_settings
from app.core.permissions import (
    PERM_ORG_MEMBER_MANAGE,
    PERM_ORG_MEMBER_READ,
    PERM_ROLE_ASSIGN,
)
from app.database.session import get_db
from app.schemas.auth import AuthPrincipal
from app.schemas.common import PageMeta, PageResponse
from app.schemas.organisation_access import (
    OrgInvitationCreateRequest,
    OrgInvitationResponse,
    OrgInvitationTokenRequest,
    OrgMemberAddRequest,
    OrgMemberDetailResponse,
    OrgMemberResponse,
    OrgRoleAssignRequest,
)
from app.schemas.rbac import UserRoleResponse
from app.services import org_access_service as org_svc
from app.services.email_service import (
    EmailProvider,
    UnconfiguredEmailProvider,
    get_email_provider,
)
from app.services.rbac_service import has_global_permission

router = APIRouter(prefix="/organisations", tags=["Organisation Access"])


@router.get("/{org_id}/members", response_model=PageResponse[OrgMemberResponse])
def list_members(
    org_id: int,
    _principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_READ, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[OrgMemberResponse]:
    items, total = org_svc.list_organisation_members(db, org_id, limit=limit, offset=offset)
    return PageResponse(
        items=[OrgMemberResponse(**i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.get("/{org_id}/members/{user_id}", response_model=OrgMemberDetailResponse)
def get_member(
    org_id: int,
    user_id: int,
    _principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_READ, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OrgMemberDetailResponse:
    return OrgMemberDetailResponse(
        **org_svc.get_organisation_member_detail(db, org_id, user_id)
    )


@router.post(
    "/{org_id}/members",
    response_model=OrgMemberDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    org_id: int,
    payload: OrgMemberAddRequest,
    principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_MANAGE, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OrgMemberDetailResponse:
    actor_is_global = has_global_permission(db, principal.user_id, PERM_ORG_MEMBER_MANAGE)
    data = org_svc.add_organisation_member(
        db,
        organisation_id=org_id,
        user_account_id=payload.user_account_id,
        role_code=payload.role_code,
        actor_user_id=principal.user_id,
        actor_is_global=actor_is_global,
    )
    return OrgMemberDetailResponse(**data)


@router.delete("/{org_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    org_id: int,
    user_id: int,
    principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_MANAGE, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
    reason_code: Annotated[str | None, Query(max_length=80)] = "org_member_removed",
) -> Response:
    actor_is_global = has_global_permission(db, principal.user_id, PERM_ORG_MEMBER_MANAGE)
    org_svc.remove_organisation_member(
        db,
        organisation_id=org_id,
        user_account_id=user_id,
        actor_user_id=principal.user_id,
        actor_is_global=actor_is_global,
        reason_code=reason_code,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{org_id}/roles", response_model=list[UserRoleResponse])
def list_org_roles(
    org_id: int,
    _principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_READ, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[UserRoleResponse]:
    rows = org_svc.list_organisation_roles_catalog(db, org_id)
    return [UserRoleResponse(**r) for r in rows]


@router.post(
    "/{org_id}/roles",
    response_model=UserRoleResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_org_role(
    org_id: int,
    payload: OrgRoleAssignRequest,
    principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_MANAGE, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> UserRoleResponse:
    actor_is_global = has_global_permission(
        db, principal.user_id, PERM_ROLE_ASSIGN
    ) or has_global_permission(db, principal.user_id, PERM_ORG_MEMBER_MANAGE)
    data = org_svc.assign_organisation_role(
        db,
        organisation_id=org_id,
        user_account_id=payload.user_account_id,
        role_code=payload.role_code,
        actor_user_id=principal.user_id,
        actor_is_global=actor_is_global,
    )
    return UserRoleResponse(**data)


@router.delete(
    "/{org_id}/members/{user_id}/roles/{user_role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_org_role(
    org_id: int,
    user_id: int,
    user_role_id: int,
    principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_MANAGE, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    actor_is_global = has_global_permission(
        db, principal.user_id, PERM_ROLE_ASSIGN
    ) or has_global_permission(db, principal.user_id, PERM_ORG_MEMBER_MANAGE)
    org_svc.revoke_organisation_role(
        db,
        organisation_id=org_id,
        user_account_id=user_id,
        user_role_id=user_role_id,
        actor_user_id=principal.user_id,
        actor_is_global=actor_is_global,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Invitations (requires migration 0002) ---


@router.post(
    "/{org_id}/invitations",
    response_model=OrgInvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    org_id: int,
    payload: OrgInvitationCreateRequest,
    principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_MANAGE, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_provider: Annotated[EmailProvider, Depends(get_email_provider)],
) -> OrgInvitationResponse:
    actor_is_global = has_global_permission(db, principal.user_id, PERM_ORG_MEMBER_MANAGE)
    inv, role, _delivered = org_svc.create_organisation_invitation(
        db,
        organisation_id=org_id,
        invitee_email=payload.invitee_email,
        role_code=payload.role_code,
        actor_user_id=principal.user_id,
        actor_is_global=actor_is_global,
        settings=settings,
        email_provider=email_provider,
    )
    return OrgInvitationResponse(
        id=inv.id,
        organisation_id=inv.organisation_id,
        invitee_email=inv.invitee_email,
        role_id=inv.role_id,
        role_code=role.code,
        status=inv.status,
        invited_by=inv.invited_by,
        accepted_by=inv.accepted_by,
        expires_at=inv.expires_at,
        responded_at=inv.responded_at,
        created_at=inv.created_at,
        email_delivery_configured=not isinstance(email_provider, UnconfiguredEmailProvider),
    )


@router.get("/{org_id}/invitations", response_model=PageResponse[OrgInvitationResponse])
def list_invitations(
    org_id: int,
    _principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_READ, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
    inv_status: Annotated[str | None, Query(alias="status", max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[OrgInvitationResponse]:
    rows, total = org_svc.list_organisation_invitations(
        db, org_id, status=inv_status, limit=limit, offset=offset
    )
    items = [
        OrgInvitationResponse(
            id=inv.id,
            organisation_id=inv.organisation_id,
            invitee_email=inv.invitee_email,
            role_id=inv.role_id,
            role_code=rcode,
            status=inv.status,
            invited_by=inv.invited_by,
            accepted_by=inv.accepted_by,
            expires_at=inv.expires_at,
            responded_at=inv.responded_at,
            created_at=inv.created_at,
        )
        for inv, rcode in rows
    ]
    return PageResponse(items=items, meta=PageMeta(total=total, limit=limit, offset=offset))


@router.delete(
    "/{org_id}/invitations/{invitation_id}",
    response_model=OrgInvitationResponse,
)
def revoke_invitation(
    org_id: int,
    invitation_id: int,
    principal: Annotated[
        AuthPrincipal,
        Depends(require_permissions(PERM_ORG_MEMBER_MANAGE, org_id_param="org_id")),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OrgInvitationResponse:
    inv = org_svc.revoke_organisation_invitation(
        db,
        organisation_id=org_id,
        invitation_id=invitation_id,
        actor_user_id=principal.user_id,
    )
    return OrgInvitationResponse(
        id=inv.id,
        organisation_id=inv.organisation_id,
        invitee_email=inv.invitee_email,
        role_id=inv.role_id,
        status=inv.status,
        invited_by=inv.invited_by,
        accepted_by=inv.accepted_by,
        expires_at=inv.expires_at,
        responded_at=inv.responded_at,
        created_at=inv.created_at,
    )


@router.post("/invitations/accept", response_model=OrgInvitationResponse)
def accept_invitation(
    payload: OrgInvitationTokenRequest,
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> OrgInvitationResponse:
    inv = org_svc.respond_to_invitation(
        db,
        raw_token=payload.token,
        accept=True,
        actor_user_id=principal.user_id,
        actor_email=principal.email,
    )
    return OrgInvitationResponse(
        id=inv.id,
        organisation_id=inv.organisation_id,
        invitee_email=inv.invitee_email,
        role_id=inv.role_id,
        status=inv.status,
        invited_by=inv.invited_by,
        accepted_by=inv.accepted_by,
        expires_at=inv.expires_at,
        responded_at=inv.responded_at,
        created_at=inv.created_at,
    )


@router.post("/invitations/reject", response_model=OrgInvitationResponse)
def reject_invitation(
    payload: OrgInvitationTokenRequest,
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> OrgInvitationResponse:
    inv = org_svc.respond_to_invitation(
        db,
        raw_token=payload.token,
        accept=False,
        actor_user_id=principal.user_id,
        actor_email=principal.email,
    )
    return OrgInvitationResponse(
        id=inv.id,
        organisation_id=inv.organisation_id,
        invitee_email=inv.invitee_email,
        role_id=inv.role_id,
        status=inv.status,
        invited_by=inv.invited_by,
        accepted_by=inv.accepted_by,
        expires_at=inv.expires_at,
        responded_at=inv.responded_at,
        created_at=inv.created_at,
    )

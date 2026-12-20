"""Organisation membership, org-scoped roles, and invitation services.

Important ownership note:
  Member 1 owns the identity/RBAC foundation for organisation membership
  backed by `identity.user_role` (where `organisation_id IS NOT NULL`) and the
  additive `identity.organisation_invitation` table (migration `0002`).
  Member 3 owns the `organisation.organisation` business profile, verification
  workflows, jobs, and recruitment domain logic.
"""

from __future__ import annotations

import hmac
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.core.permissions import GLOBAL_ONLY_PERMISSIONS, is_org_safe_permission
from app.models.extensions import OrganisationInvitation
from app.models.identity import Permission, Role, RolePermission, UserAccount, UserRole
from app.services.audit_service import record_audit_event
from app.services.auth_token_service import (
    extension_table_exists,
    generate_one_time_token,
    hash_one_time_token,
)
from app.services.email_service import EmailMessage, EmailProvider
from app.services.rbac_admin_service import assign_role_to_user, revoke_role_from_user
from app.services.rbac_service import (
    acquire_global_admin_lock,
    get_user_permissions,
    has_org_role_assignment,
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def require_invitation_table(db: Session) -> None:
    if not extension_table_exists(db, "identity", "organisation_invitation"):
        raise ServiceUnavailableError(
            "Organisation invitations require database migration 0002 "
            "(identity.organisation_invitation)",
            code="migration_required",
        )


def _validate_org_role_record(db: Session, role_code: str) -> tuple[Role, frozenset[str]]:
    """Ensure a role exists and contains strictly organisation-safe permissions."""
    role = db.execute(select(Role).where(Role.code == role_code)).scalar_one_or_none()
    if role is None:
        raise BadRequestError(f"Role '{role_code}' does not exist", code="role_not_found")

    perms = frozenset(
        db.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id)
        )
        .scalars()
        .all()
    )
    if perms & GLOBAL_ONLY_PERMISSIONS or any(not is_org_safe_permission(p) for p in perms):
        raise ForbiddenError(
            "Role contains global-only permissions and cannot be assigned at organisation scope",
            code="global_permission_in_org_scope",
        )
    return role, perms


def list_organisation_members(
    db: Session,
    organisation_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """List distinct users holding at least one role scoped to `organisation_id`."""
    member_ids_subq = (
        select(UserRole.user_account_id)
        .where(UserRole.organisation_id == organisation_id)
        .distinct()
        .subquery()
    )
    total = int(db.execute(select(func.count()).select_from(member_ids_subq)).scalar_one())

    user_rows = (
        db.execute(
            select(UserAccount)
            .where(UserAccount.id.in_(select(member_ids_subq.c.user_account_id)))
            .order_by(UserAccount.id.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    if not user_rows:
        return [], total

    uids = [u.id for u in user_rows]
    role_rows = db.execute(
        select(UserRole.id, UserRole.user_account_id, Role.code)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.organisation_id == organisation_id,
            UserRole.user_account_id.in_(uids),
        )
        .order_by(Role.code.asc(), UserRole.id.asc())
    ).all()

    roles_by_user: dict[int, list[str]] = {uid: [] for uid in uids}
    ids_by_user: dict[int, list[int]] = {uid: [] for uid in uids}
    for ur_id, uid, rcode in role_rows:
        roles_by_user[uid].append(rcode)
        ids_by_user[uid].append(ur_id)

    items = [
        {
            "user_account_id": u.id,
            "email": u.email,
            "display_name": u.display_name,
            "account_status": u.account_status,
            "organisation_id": organisation_id,
            "roles": roles_by_user[u.id],
            "assignment_ids": ids_by_user[u.id],
        }
        for u in user_rows
    ]
    return items, total


def get_organisation_member_detail(
    db: Session,
    organisation_id: int,
    user_account_id: int,
) -> dict[str, Any]:
    """Return member details and effective permissions within `organisation_id`."""
    user = db.get(UserAccount, user_account_id)
    if user is None or not has_org_role_assignment(db, user_account_id, organisation_id):
        raise NotFoundError("Organisation member not found", code="member_not_found")

    role_rows = db.execute(
        select(UserRole.id, Role.code)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.organisation_id == organisation_id,
            UserRole.user_account_id == user_account_id,
        )
        .order_by(Role.code.asc(), UserRole.id.asc())
    ).all()

    return {
        "user_account_id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "account_status": user.account_status,
        "organisation_id": organisation_id,
        "roles": [rcode for _, rcode in role_rows],
        "assignment_ids": [ur_id for ur_id, _ in role_rows],
        "effective_permissions": sorted(
            get_user_permissions(db, user_account_id, organisation_id=organisation_id)
        ),
    }


def add_organisation_member(
    db: Session,
    *,
    organisation_id: int,
    user_account_id: int,
    role_code: str,
    actor_user_id: int,
    actor_is_global: bool,
) -> dict[str, Any]:
    """Add an existing user to an organisation by assigning an org-scoped role."""
    assign_role_to_user(
        db,
        target_user_id=user_account_id,
        role_code=role_code,
        organisation_id=organisation_id,
        actor_user_id=actor_user_id,
        actor_is_global=actor_is_global,
    )
    return get_organisation_member_detail(db, organisation_id, user_account_id)


def remove_organisation_member(
    db: Session,
    *,
    organisation_id: int,
    user_account_id: int,
    actor_user_id: int,
    actor_is_global: bool,
    reason_code: str | None = "org_member_removed",
) -> int:
    """Remove all organisation-scoped role assignments for a user in `organisation_id`."""
    acquire_global_admin_lock(db)
    if user_account_id == actor_user_id and not actor_is_global:
        raise ConflictError(
            "Organisation administrators cannot remove their own membership",
            code="self_action_forbidden",
        )

    rows = (
        db.execute(
            select(UserRole).where(
                UserRole.organisation_id == organisation_id,
                UserRole.user_account_id == user_account_id,
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        raise NotFoundError("Organisation member not found", code="member_not_found")

    removed_ids = [r.id for r in rows]
    db.execute(
        delete(UserRole).where(
            UserRole.organisation_id == organisation_id,
            UserRole.user_account_id == user_account_id,
        )
    )
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="org.member.removed",
        entity_schema="identity",
        entity_table="user_role",
        entity_id=user_account_id,
        before_data={
            "organisation_id": organisation_id,
            "user_account_id": user_account_id,
            "removed_assignment_ids": removed_ids,
        },
        reason_code=reason_code,
    )
    db.commit()
    return len(removed_ids)


def assign_organisation_role(
    db: Session,
    *,
    organisation_id: int,
    user_account_id: int,
    role_code: str,
    actor_user_id: int,
    actor_is_global: bool,
) -> dict[str, Any]:
    return assign_role_to_user(
        db,
        target_user_id=user_account_id,
        role_code=role_code,
        organisation_id=organisation_id,
        actor_user_id=actor_user_id,
        actor_is_global=actor_is_global,
    )


def revoke_organisation_role(
    db: Session,
    *,
    organisation_id: int,
    user_account_id: int,
    user_role_id: int,
    actor_user_id: int,
    actor_is_global: bool,
) -> None:
    revoke_role_from_user(
        db,
        target_user_id=user_account_id,
        user_role_id=user_role_id,
        organisation_id=organisation_id,
        actor_user_id=actor_user_id,
        actor_is_global=actor_is_global,
    )


def list_organisation_roles_catalog(
    db: Session,
    organisation_id: int,
) -> list[dict[str, Any]]:
    """Return active org-role assignments scoped strictly to `organisation_id`."""
    rows = db.execute(
        select(UserRole, Role)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.organisation_id == organisation_id)
        .order_by(UserRole.user_account_id.asc(), Role.code.asc())
    ).all()
    return [
        {
            "id": ur.id,
            "user_account_id": ur.user_account_id,
            "role_id": ur.role_id,
            "role_code": role.code,
            "role_name": role.name,
            "is_system_role": role.is_system_role,
            "organisation_id": ur.organisation_id,
            "created_at": ur.created_at,
        }
        for ur, role in rows
    ]


# --- Organisation Invitations (requires migration 0002) ---


def create_organisation_invitation(
    db: Session,
    *,
    organisation_id: int,
    invitee_email: str,
    role_code: str,
    actor_user_id: int,
    actor_is_global: bool,
    settings: Settings,
    email_provider: EmailProvider,
) -> tuple[OrganisationInvitation, Role, bool]:
    """Create a single-use hashed invitation without ever returning raw tokens via API."""
    require_invitation_table(db)
    role, role_perms = _validate_org_role_record(db, role_code)

    if not actor_is_global:
        actor_org_perms = get_user_permissions(
            db, actor_user_id, organisation_id=organisation_id
        )
        if not role_perms.issubset(actor_org_perms):
            raise ForbiddenError(
                "Cannot invite a member with permissions exceeding your organisation authority",
                code="privilege_escalation_blocked",
            )

    now = datetime.now(UTC)
    existing_pending = db.execute(
        select(OrganisationInvitation).where(
            OrganisationInvitation.organisation_id == organisation_id,
            OrganisationInvitation.invitee_email == invitee_email,
            OrganisationInvitation.status == "pending",
            OrganisationInvitation.expires_at > now,
        )
    ).scalar_one_or_none()
    if existing_pending is not None:
        raise ConflictError(
            "A pending invitation already exists for this email in the organisation",
            code="invitation_exists",
        )

    raw_token = generate_one_time_token()
    invitation = OrganisationInvitation(
        organisation_id=organisation_id,
        invitee_email=invitee_email,
        role_id=role.id,
        token_hash=hash_one_time_token(raw_token),
        status="pending",
        invited_by=actor_user_id,
        expires_at=now + timedelta(hours=settings.invitation_expire_hours),
        created_by=actor_user_id,
        updated_by=actor_user_id,
    )
    db.add(invitation)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="org.invitation.created",
        entity_schema="identity",
        entity_table="organisation_invitation",
        entity_id=invitation.id,
        after_data={
            "organisation_id": organisation_id,
            "role_code": role.code,
            "status": invitation.status,
        },
    )
    db.commit()
    db.refresh(invitation)

    delivery = email_provider.send(
        EmailMessage(
            recipient=invitee_email,
            subject="You have been invited to join an organisation on Talentra",
            body_text=(
                "Use the following single-use invitation token to accept or decline:\n\n"
                f"{raw_token}\n"
            ),
            template_code="organisation_invitation",
        )
    )
    return invitation, role, delivery.delivered


def list_organisation_invitations(
    db: Session,
    organisation_id: int,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[OrganisationInvitation, str | None]], int]:
    require_invitation_table(db)
    stmt = (
        select(OrganisationInvitation, Role.code)
        .outerjoin(Role, Role.id == OrganisationInvitation.role_id)
        .where(OrganisationInvitation.organisation_id == organisation_id)
    )
    if status is not None:
        stmt = stmt.where(OrganisationInvitation.status == status)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = list(
        db.execute(
            stmt.order_by(
                OrganisationInvitation.created_at.desc(),
                OrganisationInvitation.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [(inv, rcode) for inv, rcode in rows], total


def revoke_organisation_invitation(
    db: Session,
    *,
    organisation_id: int,
    invitation_id: int,
    actor_user_id: int,
) -> OrganisationInvitation:
    require_invitation_table(db)
    invitation = db.get(OrganisationInvitation, invitation_id)
    if invitation is None or invitation.organisation_id != organisation_id:
        raise NotFoundError("Invitation not found", code="invitation_not_found")
    if invitation.status != "pending":
        raise ConflictError(
            f"Only pending invitations can be revoked (current status: '{invitation.status}')",
            code="invalid_invitation_status",
        )
    now = datetime.now(UTC)
    invitation.status = "revoked"
    invitation.responded_at = now
    invitation.updated_at = now
    invitation.updated_by = actor_user_id
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="org.invitation.revoked",
        entity_schema="identity",
        entity_table="organisation_invitation",
        entity_id=invitation.id,
        after_data={"organisation_id": organisation_id, "status": "revoked"},
    )
    db.commit()
    db.refresh(invitation)
    return invitation


def respond_to_invitation(
    db: Session,
    *,
    raw_token: str,
    accept: bool,
    actor_user_id: int,
    actor_email: str,
) -> OrganisationInvitation:
    """Atomically accept or reject a pending organisation invitation."""
    require_invitation_table(db)
    now = datetime.now(UTC)
    token_hash = hash_one_time_token(raw_token)

    stmt = select(OrganisationInvitation).where(OrganisationInvitation.token_hash == token_hash)
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    invitation = db.execute(stmt).scalar_one_or_none()

    if invitation is None or not hmac.compare_digest(invitation.token_hash, token_hash):
        raise UnauthorizedError("Invalid or expired invitation token", code="invalid_token")
    if invitation.status != "pending":
        raise ConflictError("Invitation is no longer pending", code="invitation_not_pending")
    if _as_utc(invitation.expires_at) <= now:
        raise UnauthorizedError("Invitation has expired", code="invitation_expired")

    if invitation.invitee_email.lower() != actor_email.lower():
        raise ForbiddenError(
            "Invitation belongs to a different email address",
            code="invitation_email_mismatch",
        )

    if accept:
        actor = db.get(UserAccount, actor_user_id)
        if actor is None or actor.deleted_at is not None or actor.account_status != "active":
            raise UnauthorizedError("Account is not active", code="account_inactive")
        if actor.email_verified_at is None:
            raise ForbiddenError(
                "Email address must be verified before accepting an organisation invitation",
                code="email_not_verified",
            )

    target_status = "accepted" if accept else "rejected"
    result = cast(
        CursorResult[Any],
        db.execute(
            update(OrganisationInvitation)
            .where(
                OrganisationInvitation.id == invitation.id,
                OrganisationInvitation.token_hash == token_hash,
                OrganisationInvitation.status == "pending",
                OrganisationInvitation.expires_at > now,
            )
            .values(
                status=target_status,
                accepted_by=actor_user_id if accept else None,
                responded_at=now,
                updated_at=now,
                updated_by=actor_user_id,
            )
            .execution_options(synchronize_session=False)
        ),
    )
    if result.rowcount != 1:
        raise ConflictError("Invitation has already been processed", code="invitation_not_pending")

    if accept:
        role = db.get(Role, invitation.role_id)
        if role is None:
            raise ConflictError("Invited role no longer exists", code="role_not_found")
        _validate_org_role_record(db, role.code)
        dup = db.execute(
            select(UserRole.id).where(
                UserRole.user_account_id == actor_user_id,
                UserRole.role_id == role.id,
                UserRole.organisation_id == invitation.organisation_id,
            )
        ).scalar_one_or_none()
        if dup is None:
            db.add(
                UserRole(
                    user_account_id=actor_user_id,
                    role_id=role.id,
                    organisation_id=invitation.organisation_id,
                    created_by=actor_user_id,
                )
            )

    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code=f"org.invitation.{target_status}",
        entity_schema="identity",
        entity_table="organisation_invitation",
        entity_id=invitation.id,
        after_data={
            "organisation_id": invitation.organisation_id,
            "status": target_status,
        },
    )
    db.commit()
    db.refresh(invitation)
    return invitation

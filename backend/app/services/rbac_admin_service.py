"""RBAC bootstrap and role/permission administration services.

ALL mutating operations capable of affecting global `user:manage` membership
acquire `acquire_global_admin_lock(db)` FIRST to maintain canonical lock order
and serialize concurrent administrator/role changes on PostgreSQL.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.permissions import (
    CANONICAL_ROLE_BY_CODE,
    CANONICAL_SYSTEM_ROLES,
    GLOBAL_ONLY_PERMISSIONS,
    PERM_USER_MANAGE,
    PERMISSION_BY_CODE,
    PERMISSION_CATALOG,
    is_org_safe_permission,
)
from app.models.identity import Permission, Role, RolePermission, UserAccount, UserRole
from app.schemas.rbac import RbacBootstrapSummary
from app.services.audit_service import record_audit_event, snapshot_model
from app.services.rbac_service import (
    acquire_global_admin_lock,
    get_active_global_permission_holder_ids,
    get_global_user_permissions,
    get_user_permissions,
)

_ROLE_FIELDS = ("id", "code", "name", "is_system_role")
_USER_ROLE_FIELDS = ("id", "user_account_id", "role_id", "organisation_id")


def _serialize_permission(perm: Permission) -> dict[str, Any]:
    spec = PERMISSION_BY_CODE.get(perm.code)
    return {
        "id": perm.id,
        "code": perm.code,
        "description": perm.description,
        "scope": spec.scope if spec else "custom",
        "is_system": spec.is_system if spec else False,
    }


def _get_role_or_404(db: Session, role_id: int) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise NotFoundError("Role not found", code="role_not_found")
    return role


def _get_role_permission_codes(db: Session, role_id: int) -> frozenset[str]:
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
    )
    return frozenset(db.execute(stmt).scalars().all())


def _has_other_global_user_manage_source(
    db: Session,
    *,
    excluded_user_role_id: int | None = None,
    excluded_role_permission: tuple[int, int] | None = None,
) -> list[int]:
    """Return active global user_account IDs still holding `user:manage` after removal."""
    stmt = (
        select(UserRole.user_account_id)
        .join(UserAccount, UserAccount.id == UserRole.user_account_id)
        .join(Role, Role.id == UserRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            UserRole.organisation_id.is_(None),
            UserAccount.account_status == "active",
            UserAccount.deleted_at.is_(None),
            Permission.code == PERM_USER_MANAGE,
        )
        .distinct()
    )
    if excluded_user_role_id is not None:
        stmt = stmt.where(UserRole.id != excluded_user_role_id)
    if excluded_role_permission is not None:
        role_id, perm_id = excluded_role_permission
        stmt = stmt.where(
            ~(
                (RolePermission.role_id == role_id)
                & (RolePermission.permission_id == perm_id)
            )
        )
    return list(db.execute(stmt).scalars().all())


# --- A2. Idempotent RBAC Bootstrap ---


def bootstrap_rbac(db: Session, *, dry_run: bool = True) -> RbacBootstrapSummary:
    """Idempotently sync canonical permissions, system roles, and role-permission links.

    - Preserves custom roles and unknown permissions (never deletes records).
    - Detects conflicting/duplicate system-role or global user_role anomalies.
    - Never grants privileged roles to users.
    - When `dry_run=True`, performs checks inside a transaction and rolls back.
    """
    acquire_global_admin_lock(db)
    conflicts: list[str] = []
    permissions_created: list[str] = []
    permissions_existing = 0
    roles_created: list[str] = []
    roles_existing = 0
    rp_created = 0
    rp_existing = 0

    existing_perms = {
        p.code: p for p in db.execute(select(Permission)).scalars().all()
    }
    for spec in PERMISSION_CATALOG:
        if spec.code in existing_perms:
            permissions_existing += 1
        else:
            perm = Permission(code=spec.code, description=spec.description)
            db.add(perm)
            db.flush()
            existing_perms[spec.code] = perm
            permissions_created.append(spec.code)

    existing_roles = {r.code: r for r in db.execute(select(Role)).scalars().all()}
    for rspec in CANONICAL_SYSTEM_ROLES:
        role = existing_roles.get(rspec.code)
        if role is not None:
            if not role.is_system_role:
                conflicts.append(
                    f"Existing role '{rspec.code}' is marked is_system_role=False "
                    "(expected canonical system role)."
                )
            roles_existing += 1
        else:
            role = Role(code=rspec.code, name=rspec.name, is_system_role=rspec.is_system_role)
            db.add(role)
            db.flush()
            existing_roles[rspec.code] = role
            roles_created.append(rspec.code)

        current_perm_ids = set(
            db.execute(
                select(RolePermission.permission_id).where(RolePermission.role_id == role.id)
            )
            .scalars()
            .all()
        )
        for pcode in rspec.permission_codes:
            perm = existing_perms[pcode]
            if perm.id in current_perm_ids:
                rp_existing += 1
            else:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))
                current_perm_ids.add(perm.id)
                rp_created += 1

    # Detect duplicate NULL-organisation user_role rows (known schema defect).
    dup_rows = db.execute(
        select(UserRole.user_account_id, UserRole.role_id, func.count(UserRole.id))
        .where(UserRole.organisation_id.is_(None))
        .group_by(UserRole.user_account_id, UserRole.role_id)
        .having(func.count(UserRole.id) > 1)
    ).all()
    for uid, rid, cnt in dup_rows:
        conflicts.append(
            f"Duplicate global user_role detected: user_account_id={uid}, role_id={rid} (x{cnt})."
        )

    db.flush()
    if dry_run:
        db.rollback()
    else:
        db.commit()

    return RbacBootstrapSummary(
        dry_run=dry_run,
        permissions_created=permissions_created,
        permissions_existing=permissions_existing,
        roles_created=roles_created,
        roles_existing=roles_existing,
        role_permissions_created=rp_created,
        role_permissions_existing=rp_existing,
        conflicts=conflicts,
    )


# --- A3. Role & Permission Read / Admin Operations ---


def list_permissions(db: Session) -> list[dict[str, Any]]:
    perms = db.execute(select(Permission).order_by(Permission.code.asc())).scalars().all()
    return [_serialize_permission(p) for p in perms]


def list_roles(
    db: Session,
    *,
    is_system_role: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Role], int]:
    stmt = select(Role)
    if is_system_role is not None:
        stmt = stmt.where(Role.is_system_role.is_(is_system_role))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    items = list(
        db.execute(stmt.order_by(Role.code.asc(), Role.id.asc()).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    return items, total


def get_role_detail(db: Session, role_id: int) -> dict[str, Any]:
    role = _get_role_or_404(db, role_id)
    perms = (
        db.execute(
            select(Permission)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id)
            .order_by(Permission.code.asc())
        )
        .scalars()
        .all()
    )
    return {
        "id": role.id,
        "code": role.code,
        "name": role.name,
        "is_system_role": role.is_system_role,
        "created_at": role.created_at,
        "updated_at": role.updated_at,
        "permissions": [_serialize_permission(p) for p in perms],
    }


def list_role_permissions(db: Session, role_id: int) -> list[dict[str, Any]]:
    _get_role_or_404(db, role_id)
    perms = (
        db.execute(
            select(Permission)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
            .order_by(Permission.code.asc())
        )
        .scalars()
        .all()
    )
    return [_serialize_permission(p) for p in perms]


def create_custom_role(
    db: Session,
    *,
    code: str,
    name: str,
    actor_user_id: int,
) -> Role:
    acquire_global_admin_lock(db)
    existing = db.execute(select(Role.id).where(Role.code == code)).scalar_one_or_none()
    if existing is not None or code in CANONICAL_ROLE_BY_CODE:
        raise ConflictError(f"Role code '{code}' already exists or is reserved", code="role_exists")

    role = Role(
        code=code,
        name=name,
        is_system_role=False,
        created_by=actor_user_id,
        updated_by=actor_user_id,
    )
    db.add(role)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="rbac.role.created",
        entity_schema="identity",
        entity_table="role",
        entity_id=role.id,
        after_data=snapshot_model(role, _ROLE_FIELDS),
    )
    db.commit()
    db.refresh(role)
    return role


def update_custom_role(
    db: Session,
    role_id: int,
    *,
    name: str,
    actor_user_id: int,
) -> Role:
    acquire_global_admin_lock(db)
    role = _get_role_or_404(db, role_id)
    if role.is_system_role:
        raise ForbiddenError("Protected system roles cannot be modified", code="system_role_locked")
    if role.name == name:
        return role

    before = snapshot_model(role, _ROLE_FIELDS)
    role.name = name
    role.updated_at = datetime.now(UTC)
    role.updated_by = actor_user_id
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="rbac.role.updated",
        entity_schema="identity",
        entity_table="role",
        entity_id=role.id,
        before_data=before,
        after_data=snapshot_model(role, _ROLE_FIELDS),
    )
    db.commit()
    db.refresh(role)
    return role


def assign_permission_to_role(
    db: Session,
    role_id: int,
    *,
    permission_code: str,
    actor_user_id: int,
) -> dict[str, Any]:
    acquire_global_admin_lock(db)
    role = _get_role_or_404(db, role_id)
    if role.is_system_role:
        raise ForbiddenError(
            "Permissions on protected system roles cannot be modified via API",
            code="system_role_locked",
        )
    perm = db.execute(
        select(Permission).where(Permission.code == permission_code)
    ).scalar_one_or_none()
    if perm is None:
        raise BadRequestError(
            f"Permission '{permission_code}' does not exist",
            code="permission_not_found",
        )

    # Anti-escalation: actor must globally hold the permission they are granting.
    actor_global_perms = get_global_user_permissions(db, actor_user_id)
    if permission_code not in actor_global_perms:
        raise ForbiddenError(
            "Cannot assign a permission beyond your own global authority",
            code="privilege_escalation_blocked",
        )

    # Anti-poisoning: global-only permissions cannot be added to a role that is
    # already assigned at organisation scope or referenced by a pending invitation.
    if permission_code in GLOBAL_ONLY_PERMISSIONS or not is_org_safe_permission(permission_code):
        in_org_role = db.execute(
            select(UserRole.id)
            .where(UserRole.role_id == role.id, UserRole.organisation_id.is_not(None))
            .limit(1)
        ).scalar_one_or_none()
        if in_org_role is not None:
            raise ConflictError(
                "Cannot add a global-only permission to a role assigned at organisation scope",
                code="role_in_org_scope",
            )
        from app.models.extensions import OrganisationInvitation
        from app.services.auth_token_service import extension_table_exists

        if extension_table_exists(db, "identity", "organisation_invitation"):
            pending_inv = db.execute(
                select(OrganisationInvitation.id)
                .where(
                    OrganisationInvitation.role_id == role.id,
                    OrganisationInvitation.status == "pending",
                )
                .limit(1)
            ).scalar_one_or_none()
            if pending_inv is not None:
                raise ConflictError(
                    "Cannot add a global-only permission to a role used by a pending invitation",
                    code="role_in_org_scope",
                )

    existing = db.execute(
        select(RolePermission).where(
            RolePermission.role_id == role.id,
            RolePermission.permission_id == perm.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return _serialize_permission(perm)

    link = RolePermission(role_id=role.id, permission_id=perm.id, created_by=actor_user_id)
    db.add(link)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="rbac.role_permission.granted",
        entity_schema="identity",
        entity_table="role_permission",
        entity_id=link.id,
        after_data={"role_id": role.id, "role_code": role.code, "permission_code": perm.code},
    )
    db.commit()
    return _serialize_permission(perm)


def remove_permission_from_role(
    db: Session,
    role_id: int,
    permission_id: int,
    *,
    actor_user_id: int,
) -> None:
    acquire_global_admin_lock(db)
    role = _get_role_or_404(db, role_id)
    if role.is_system_role:
        raise ForbiddenError(
            "Permissions on protected system roles cannot be modified via API",
            code="system_role_locked",
        )
    perm = db.get(Permission, permission_id)
    if perm is None:
        raise NotFoundError("Permission not found", code="permission_not_found")

    link = db.execute(
        select(RolePermission).where(
            RolePermission.role_id == role.id,
            RolePermission.permission_id == perm.id,
        )
    ).scalar_one_or_none()
    if link is None:
        raise NotFoundError("Permission is not assigned to this role", code="link_not_found")

    if perm.code == PERM_USER_MANAGE:
        remaining = _has_other_global_user_manage_source(
            db,
            excluded_role_permission=(role.id, perm.id),
        )
        if not remaining:
            raise ConflictError(
                "Removing this permission would leave zero active global user:manage admins",
                code="last_admin_protected",
            )

    link_id = link.id
    db.delete(link)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="rbac.role_permission.revoked",
        entity_schema="identity",
        entity_table="role_permission",
        entity_id=link_id,
        before_data={"role_id": role.id, "role_code": role.code, "permission_code": perm.code},
    )
    db.commit()


def _serialize_user_role(ur: UserRole, role: Role) -> dict[str, Any]:
    return {
        "id": ur.id,
        "user_account_id": ur.user_account_id,
        "role_id": ur.role_id,
        "role_code": role.code,
        "role_name": role.name,
        "is_system_role": role.is_system_role,
        "organisation_id": ur.organisation_id,
        "created_at": ur.created_at,
    }


def list_user_effective_roles(
    db: Session,
    user_id: int,
    *,
    organisation_id: int | None = None,
) -> dict[str, Any]:
    user = db.get(UserAccount, user_id)
    if user is None:
        raise NotFoundError("User not found", code="user_not_found")

    stmt = (
        select(UserRole, Role)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_account_id == user_id)
    )
    if organisation_id is not None:
        stmt = stmt.where(UserRole.organisation_id == organisation_id)
    rows = db.execute(stmt.order_by(UserRole.id.asc())).all()

    global_perms = sorted(get_global_user_permissions(db, user_id))
    effective_perms = sorted(
        get_user_permissions(db, user_id, organisation_id=organisation_id)
    )
    return {
        "user_account_id": user_id,
        "organisation_id": organisation_id,
        "assignments": [_serialize_user_role(ur, role) for ur, role in rows],
        "global_permissions": global_perms,
        "effective_permissions": effective_perms,
    }


def assign_role_to_user(
    db: Session,
    *,
    target_user_id: int,
    role_code: str,
    organisation_id: int | None,
    actor_user_id: int,
    actor_is_global: bool,
) -> dict[str, Any]:
    """Assign a role to a user with strict global/org boundary and escalation checks."""
    acquire_global_admin_lock(db)

    if target_user_id == actor_user_id:
        raise ForbiddenError(
            "Self-assignment of roles is not permitted",
            code="self_promotion_blocked",
        )

    target_user = db.get(UserAccount, target_user_id)
    if target_user is None or target_user.deleted_at is not None:
        raise NotFoundError("User not found", code="user_not_found")

    role = db.execute(select(Role).where(Role.code == role_code)).scalar_one_or_none()
    if role is None:
        raise BadRequestError(f"Role '{role_code}' does not exist", code="role_not_found")

    role_perms = _get_role_permission_codes(db, role.id)

    if organisation_id is None:
        if not actor_is_global:
            raise ForbiddenError(
                "Organisation administrators cannot assign global roles",
                code="global_role_forbidden",
            )
        actor_global_perms = get_global_user_permissions(db, actor_user_id)
        if not role_perms.issubset(actor_global_perms):
            raise ForbiddenError(
                "Cannot assign a role containing permissions beyond your global authority",
                code="privilege_escalation_blocked",
            )
    else:
        # Org-scoped roles can NEVER contain global-only permissions.
        if role_perms & GLOBAL_ONLY_PERMISSIONS:
            raise ForbiddenError(
                "Cannot assign a role containing global-only permissions at organisation scope",
                code="global_permission_in_org_scope",
            )
        for pcode in role_perms:
            if not is_org_safe_permission(pcode):
                raise ForbiddenError(
                    "Role contains permissions not permitted for organisation scope",
                    code="global_permission_in_org_scope",
                )
        if not actor_is_global:
            actor_org_perms = get_user_permissions(
                db,
                actor_user_id,
                organisation_id=organisation_id,
            )
            if not role_perms.issubset(actor_org_perms):
                raise ForbiddenError(
                    "Cannot assign a role exceeding your organisation permissions",
                    code="privilege_escalation_blocked",
                )

    # Explicit NULL-safe duplicate check (works around nullable UNIQUE defect).
    dup_stmt = select(UserRole).where(
        UserRole.user_account_id == target_user_id,
        UserRole.role_id == role.id,
        UserRole.organisation_id.is_(None)
        if organisation_id is None
        else UserRole.organisation_id == organisation_id,
    )
    existing = db.execute(dup_stmt).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("Role is already assigned in this scope", code="role_already_assigned")

    assignment = UserRole(
        user_account_id=target_user_id,
        role_id=role.id,
        organisation_id=organisation_id,
        created_by=actor_user_id,
    )
    db.add(assignment)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="rbac.user_role.assigned",
        entity_schema="identity",
        entity_table="user_role",
        entity_id=assignment.id,
        after_data={
            **snapshot_model(assignment, _USER_ROLE_FIELDS),
            "role_code": role.code,
            "scope": "global" if organisation_id is None else f"org:{organisation_id}",
        },
    )
    db.commit()
    db.refresh(assignment)
    return _serialize_user_role(assignment, role)


def revoke_role_from_user(
    db: Session,
    *,
    target_user_id: int,
    user_role_id: int,
    organisation_id: int | None,
    actor_user_id: int,
    actor_is_global: bool,
) -> None:
    """Revoke a user_role assignment with last-global-admin and tenant-scope guards."""
    acquire_global_admin_lock(db)

    assignment = db.get(UserRole, user_role_id)
    if assignment is None or assignment.user_account_id != target_user_id:
        raise NotFoundError("Role assignment not found", code="role_assignment_not_found")

    if assignment.organisation_id is None and not actor_is_global:
        raise ForbiddenError(
            "Organisation administrators cannot revoke global roles",
            code="global_role_forbidden",
        )
    if not actor_is_global and assignment.organisation_id != organisation_id:
        raise ForbiddenError(
            "Cannot revoke a role belonging to another organisation",
            code="cross_org_denied",
        )

    role = db.get(Role, assignment.role_id)
    role_code = role.code if role else "unknown"

    if assignment.organisation_id is None:
        role_perms = _get_role_permission_codes(db, assignment.role_id)
        if PERM_USER_MANAGE in role_perms:
            if target_user_id == actor_user_id:
                raise ConflictError(
                    "Administrators cannot revoke their own global user:manage role",
                    code="self_action_forbidden",
                )
            current_holders = get_active_global_permission_holder_ids(
                db,
                PERM_USER_MANAGE,
                for_update=True,
            )
            remaining = _has_other_global_user_manage_source(
                db,
                excluded_user_role_id=assignment.id,
            )
            if target_user_id in current_holders and not remaining:
                raise ConflictError(
                    "Cannot revoke the last active global user:manage administrator role",
                    code="last_admin_protected",
                )

    before = {
        **snapshot_model(assignment, _USER_ROLE_FIELDS),
        "role_code": role_code,
        "scope": (
            "global"
            if assignment.organisation_id is None
            else f"org:{assignment.organisation_id}"
        ),
    }
    assignment_id = assignment.id
    db.delete(assignment)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="rbac.user_role.revoked",
        entity_schema="identity",
        entity_table="user_role",
        entity_id=assignment_id,
        before_data=before,
    )
    db.commit()

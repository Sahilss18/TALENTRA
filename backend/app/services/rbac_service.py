"""Role-based access control queries over existing identity.role/permission tables."""

from __future__ import annotations

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.core.permissions import PERM_USER_MANAGE
from app.models.identity import Permission, Role, RolePermission, UserAccount, UserRole

GLOBAL_USER_MANAGE_LOCK_KEY = "talentra:global_user_manage"


def acquire_global_admin_lock(
    db: Session,
    *,
    lock_key: str = GLOBAL_USER_MANAGE_LOCK_KEY,
) -> None:
    """Acquire the canonical transaction-scoped PostgreSQL advisory lock.

    Lock-ordering invariant (prevents deadlocks and concurrent loss of the last
    active global `user:manage` administrator):
      1. Acquire `acquire_global_admin_lock(db)` FIRST.
      2. Lock target `identity.user_account` (or RBAC) rows with `FOR UPDATE`.
      3. Re-read current state and active global `user:manage` holders.
      4. Apply mutations inside the SAME transaction (this helper NEVER commits).

    IMPORTANT: Future RBAC mutation services that assign/revoke `user_role`,
    `role_permission`, or delete `role` records affecting global `user:manage`
    MUST acquire this same lock FIRST. On non-PostgreSQL engines (e.g., SQLite
    unit tests), this helper is a no-op.
    """
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": lock_key},
        )


def _org_scope_predicate(organisation_id: int | None):
    if organisation_id is None:
        return UserRole.organisation_id.is_(None)
    return or_(
        UserRole.organisation_id.is_(None),
        UserRole.organisation_id == organisation_id,
    )


def get_global_user_permissions(db: Session, user_id: int) -> frozenset[str]:
    """Return permissions granted ONLY through global roles (`organisation_id IS NULL`)."""
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_account_id == user_id,
            UserRole.organisation_id.is_(None),
        )
        .distinct()
    )
    return frozenset(db.execute(stmt).scalars().all())


def has_global_permission(db: Session, user_id: int, permission_code: str) -> bool:
    """Return True only if the user holds `permission_code` via a global role."""
    return permission_code in get_global_user_permissions(db, user_id)


def get_active_global_permission_holder_ids(
    db: Session,
    permission_code: str,
    *,
    for_update: bool = False,
) -> list[int]:
    """Return active, non-deleted user IDs holding a global permission.

    On PostgreSQL, callers mutating global `user:manage` membership MUST call
    `acquire_global_admin_lock(db)` FIRST so concurrent `user_role` and
    `role_permission` changes are serialized alongside `user_account` locks.
    `for_update=True` additionally locks matching `user_account` rows.
    """
    if for_update and permission_code == PERM_USER_MANAGE:
        acquire_global_admin_lock(db)

    subq = (
        select(UserRole.user_account_id)
        .join(Role, Role.id == UserRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            UserRole.organisation_id.is_(None),
            Permission.code == permission_code,
        )
        .distinct()
    )
    stmt = (
        select(UserAccount.id)
        .where(
            UserAccount.id.in_(subq),
            UserAccount.account_status == "active",
            UserAccount.deleted_at.is_(None),
        )
        .order_by(UserAccount.id)
    )
    if for_update and db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    return list(db.execute(stmt).scalars().all())


def get_user_role_codes(
    db: Session,
    user_id: int,
    *,
    organisation_id: int | None = None,
) -> frozenset[str]:
    """Return active role codes for a user (global + optional organisation scope)."""
    stmt = (
        select(Role.code)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_account_id == user_id,
            _org_scope_predicate(organisation_id),
        )
        .distinct()
    )
    return frozenset(db.execute(stmt).scalars().all())


def get_user_permissions(
    db: Session,
    user_id: int,
    *,
    organisation_id: int | None = None,
) -> frozenset[str]:
    """Return permission codes granted via global and optional org-scoped roles."""
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_account_id == user_id,
            _org_scope_predicate(organisation_id),
        )
        .distinct()
    )
    return frozenset(db.execute(stmt).scalars().all())


def has_org_role_assignment(db: Session, user_id: int, organisation_id: int) -> bool:
    """Return True if the user holds at least one role scoped to the given organisation."""
    stmt = (
        select(UserRole.id)
        .where(
            UserRole.user_account_id == user_id,
            UserRole.organisation_id == organisation_id,
        )
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none() is not None


def has_permission(
    db: Session,
    user_id: int,
    permission_code: str,
    *,
    organisation_id: int | None = None,
) -> bool:
    """Check whether the user possesses a single permission code."""
    return permission_code in get_user_permissions(
        db,
        user_id,
        organisation_id=organisation_id,
    )

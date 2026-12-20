"""Role-based access control queries over existing identity.role/permission tables."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.identity import Permission, Role, RolePermission, UserRole


def _org_scope_predicate(organisation_id: int | None):
    if organisation_id is None:
        return UserRole.organisation_id.is_(None)
    return or_(
        UserRole.organisation_id.is_(None),
        UserRole.organisation_id == organisation_id,
    )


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

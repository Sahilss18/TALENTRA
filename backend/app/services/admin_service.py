"""Administrative user-lifecycle services reusing Phase 3 session revocation & AuditService."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal, cast

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.permissions import PERM_USER_MANAGE
from app.models.identity import UserAccount
from app.services.audit_service import record_audit_event, snapshot_model
from app.services.rbac_service import (
    acquire_global_admin_lock,
    get_active_global_permission_holder_ids,
)
from app.services.session_service import revoke_all_user_sessions

# Minimize PII inside immutable audit_event JSONB payloads (no email/phone/display_name).
_USER_SNAPSHOT_FIELDS = (
    "id",
    "account_status",
    "deleted_at",
)

# Explicit allowed account_status transitions.
# Soft-deleted accounts (`deleted_at IS NOT NULL`) cannot transition at all.
ALLOWED_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"active", "suspended", "closed"}),
    "active": frozenset({"suspended", "closed"}),
    "suspended": frozenset({"active", "closed"}),
    "closed": frozenset(),
}

_USER_SORT = {
    "id": UserAccount.id,
    "email": UserAccount.email,
    "created_at": UserAccount.created_at,
    "account_status": UserAccount.account_status,
}


def list_users(
    db: Session,
    *,
    account_status: str | None = None,
    include_deleted: bool = False,
    q: str | None = None,
    sort_by: str = "created_at",
    sort_dir: Literal["asc", "desc"] = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[UserAccount], int]:
    """List user accounts for administrators (never returns credentials)."""
    if sort_by not in _USER_SORT:
        allowed = ", ".join(sorted(_USER_SORT))
        raise BadRequestError(
            f"Unsupported sort_by '{sort_by}'. Allowed values: {allowed}",
            code="invalid_sort",
        )

    stmt = select(UserAccount)
    if not include_deleted:
        stmt = stmt.where(UserAccount.deleted_at.is_(None))
    if account_status is not None:
        stmt = stmt.where(UserAccount.account_status == account_status)
    if q:
        safe = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{safe}%"
        stmt = stmt.where(
            UserAccount.email.ilike(pattern, escape="\\")
            | UserAccount.display_name.ilike(pattern, escape="\\")
        )

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    order_col = _USER_SORT[sort_by]
    stmt = stmt.order_by(
        order_col.desc() if sort_dir == "desc" else order_col.asc(),
        UserAccount.id.asc(),
    )
    items = list(db.execute(stmt.limit(limit).offset(offset)).scalars().all())
    return items, total


def get_user_admin(
    db: Session,
    user_id: int,
    *,
    for_update: bool = False,
) -> UserAccount:
    """Fetch a user account; when `for_update=True`, re-read and lock on PostgreSQL."""
    if not for_update:
        user = db.get(UserAccount, user_id)
    else:
        stmt = (
            select(UserAccount)
            .where(UserAccount.id == user_id)
            .execution_options(populate_existing=True)
        )
        if db.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        user = db.execute(stmt).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found", code="user_not_found")
    return user


def _guard_admin_deactivation(db: Session, *, target_user_id: int, actor_user_id: int) -> None:
    """Prevent self-lockout and removal of the last active global user:manage admin."""
    if target_user_id == actor_user_id:
        raise ConflictError(
            "Administrators cannot deactivate, close, or delete their own account",
            code="self_action_forbidden",
        )
    active_holders = get_active_global_permission_holder_ids(
        db,
        PERM_USER_MANAGE,
        for_update=True,
    )
    if target_user_id in active_holders and len(active_holders) <= 1:
        raise ConflictError(
            "Cannot deactivate or delete the last active global user:manage administrator",
            code="last_admin_protected",
        )


def update_user_status(
    db: Session,
    user_id: int,
    *,
    account_status: str,
    actor_user_id: int,
    reason_code: str | None = None,
) -> UserAccount:
    """Update a user's account_status with canonical locking, transition, and admin guards."""
    # Canonical lock order: 1) advisory lock, 2) target user_account FOR UPDATE.
    acquire_global_admin_lock(db)
    user = get_user_admin(db, user_id, for_update=True)
    if user.deleted_at is not None:
        raise ConflictError(
            "Cannot change status of a soft-deleted account",
            code="account_deleted",
        )

    # No-op status update does not bump updated_at or emit a redundant audit event.
    if account_status == user.account_status:
        return user

    allowed = ALLOWED_STATUS_TRANSITIONS.get(user.account_status, frozenset())
    if account_status not in allowed:
        raise ConflictError(
            f"Transition from '{user.account_status}' to '{account_status}' is not allowed",
            code="invalid_status_transition",
        )

    if account_status != "active":
        _guard_admin_deactivation(db, target_user_id=user.id, actor_user_id=actor_user_id)

    before = snapshot_model(user, _USER_SNAPSHOT_FIELDS)
    now = datetime.now(UTC)

    # Atomic conditional UPDATE prevents reviving a concurrently soft-deleted row
    # even on engines where SELECT ... FOR UPDATE is a no-op (e.g., SQLite).
    res = cast(
        CursorResult[Any],
        db.execute(
            update(UserAccount)
            .where(
                UserAccount.id == user.id,
                UserAccount.deleted_at.is_(None),
                UserAccount.account_status == before["account_status"],
            )
            .values(
                account_status=account_status,
                updated_at=now,
                updated_by=actor_user_id,
            )
            .execution_options(synchronize_session=False)
        ),
    )
    if res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "Account was modified concurrently or soft-deleted",
            code="account_deleted",
        )
    db.refresh(user)

    if account_status != "active":
        revoke_all_user_sessions(
            db,
            user.id,
            actor_user_id=actor_user_id,
            reason_code=reason_code or f"status_{account_status}",
        )

    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="admin.user.status_updated",
        entity_schema="identity",
        entity_table="user_account",
        entity_id=user.id,
        before_data=before,
        after_data=snapshot_model(user, _USER_SNAPSHOT_FIELDS),
        reason_code=reason_code,
    )
    db.commit()
    db.refresh(user)
    return user


def soft_delete_user(
    db: Session,
    user_id: int,
    *,
    actor_user_id: int,
    reason_code: str | None = "admin_soft_delete",
) -> UserAccount:
    """Soft-delete a user (`deleted_at`), guard self/last-admin, close sessions, and audit."""
    # Canonical lock order: 1) advisory lock, 2) target user_account FOR UPDATE.
    acquire_global_admin_lock(db)
    user = get_user_admin(db, user_id, for_update=True)
    if user.deleted_at is not None:
        raise ConflictError("Account is already soft-deleted", code="account_already_deleted")

    _guard_admin_deactivation(db, target_user_id=user.id, actor_user_id=actor_user_id)

    before = snapshot_model(user, _USER_SNAPSHOT_FIELDS)
    now = datetime.now(UTC)

    user.deleted_at = now
    user.account_status = "closed"
    user.updated_at = now
    user.updated_by = actor_user_id
    revoke_all_user_sessions(
        db,
        user.id,
        actor_user_id=actor_user_id,
        reason_code=reason_code or "admin_soft_delete",
        now=now,
    )
    db.flush()

    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="admin.user.soft_deleted",
        entity_schema="identity",
        entity_table="user_account",
        entity_id=user.id,
        before_data=before,
        after_data=snapshot_model(user, _USER_SNAPSHOT_FIELDS),
        reason_code=reason_code,
    )
    db.commit()
    db.refresh(user)
    return user

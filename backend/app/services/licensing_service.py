"""Licensing, registered-device, login-attempt, and session-revocation services."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import distinct, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.identity import AuditEvent, UserAccount, UserSession
from app.models.licensing import (
    Licence,
    LoginAttempt,
    RegisteredDevice,
    SeatAllocation,
    SessionRevocation,
)
from app.services.audit_service import record_audit_event, snapshot_model

LICENCE_STATUS_VALUES = frozenset({"active", "suspended", "expired", "revoked"})
ALLOWED_LICENCE_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "active": frozenset({"suspended", "expired", "revoked"}),
    "suspended": frozenset({"active", "expired", "revoked"}),
    "expired": frozenset(),
    "revoked": frozenset(),
}

_LICENCE_FIELDS = (
    "id",
    "subscription_id",
    "max_users",
    "max_devices_per_user",
    "status",
)
_SEAT_FIELDS = ("id", "licence_id", "user_account_id", "allocated_at", "released_at")
_DEVICE_FIELDS = ("id", "user_account_id", "device_identifier", "revoked_at", "revoked_by")


def _dialect_supports_for_update(db: Session) -> bool:
    bind = db.get_bind()
    return bind.dialect.name == "postgresql"


def is_account_locked_out(
    db: Session,
    *,
    user_account_id: int | None,
    ip_address: str | None = None,
    settings: Settings,
    now: datetime | None = None,
) -> bool:
    """Return True if failed attempts within the rolling window exceed the threshold.

    Uses the existing `licensing.login_attempt` table with no schema change.
    Counting failures since the last successful login avoids keeping legitimate
    users locked out after they recover access.
    """
    if not settings.auth_lockout_enabled or user_account_id is None:
        return False

    current = now or datetime.now(UTC)
    window_start = current - timedelta(minutes=settings.auth_lockout_window_minutes)

    last_success_at = db.execute(
        select(func.max(LoginAttempt.attempted_at)).where(
            LoginAttempt.user_account_id == user_account_id,
            LoginAttempt.success.is_(True),
            LoginAttempt.attempted_at >= window_start,
        )
    ).scalar_one_or_none()
    last_reset_at = db.execute(
        select(func.max(AuditEvent.occurred_at)).where(
            AuditEvent.actor_user_id == user_account_id,
            AuditEvent.action_code == "auth.password.reset_completed",
            AuditEvent.occurred_at >= window_start,
        )
    ).scalar_one_or_none()

    # Use immutable success and password-reset markers so historical failed
    # login_attempt rows are never deleted or mutated (full auditability).
    strict_after = False
    effective_start = window_start
    for marker in (last_success_at, last_reset_at):
        if marker is not None:
            normalized = marker.replace(tzinfo=UTC) if marker.tzinfo is None else marker
            if normalized >= effective_start:
                effective_start = normalized
                strict_after = True

    time_predicate = (
        LoginAttempt.attempted_at > effective_start
        if strict_after
        else LoginAttempt.attempted_at >= effective_start
    )
    failed_count = int(
        db.execute(
            select(func.count(LoginAttempt.id)).where(
                LoginAttempt.user_account_id == user_account_id,
                LoginAttempt.success.is_(False),
                LoginAttempt.failure_reason == "invalid_credentials",
                time_predicate,
            )
        ).scalar_one()
    )
    _ = ip_address  # Reserved for optional IP-level throttling when Redis is enabled.
    return failed_count >= settings.auth_lockout_max_attempts


def record_login_attempt(
    db: Session,
    *,
    user_account_id: int | None,
    device_identifier: str | None,
    success: bool,
    failure_reason: str | None = None,
    ip_address: str | None = None,
) -> LoginAttempt:
    """Persist an authentication attempt in licensing.login_attempt."""
    attempt = LoginAttempt(
        user_account_id=user_account_id,
        device_identifier=device_identifier,
        attempted_at=datetime.now(UTC),
        success=success,
        failure_reason=failure_reason,
        ip_address=ip_address,
    )
    db.add(attempt)
    return attempt


def get_active_licence_for_user(
    db: Session,
    user_id: int,
    *,
    for_update: bool = False,
) -> Licence | None:
    """Return the active licence allocated to a user via licensing.seat_allocation.

    Mirrors `licensing.assert_device_capacity` ordering (`ORDER BY l.id LIMIT 1`)
    and locks the licence row with `FOR UPDATE OF l` on PostgreSQL.
    """
    stmt = (
        select(Licence)
        .join(SeatAllocation, SeatAllocation.licence_id == Licence.id)
        .where(
            SeatAllocation.user_account_id == user_id,
            SeatAllocation.released_at.is_(None),
            Licence.status == "active",
        )
        .order_by(Licence.id)
        .limit(1)
    )
    if for_update and _dialect_supports_for_update(db):
        stmt = stmt.with_for_update(of=Licence)
    return db.execute(stmt).scalar_one_or_none()


def enforce_device_capacity(
    db: Session,
    user_id: int,
    device_identifier: str,
    *,
    now: datetime | None = None,
) -> None:
    """Enforce `licensing.licence.max_devices_per_user` under a transactional row lock.

    Existing schema behavior:
    - If a user holds no active seat/licence, no device cap is defined and login proceeds.
    - Re-authenticating from a `device_identifier` that already holds an active unexpired
      session is permitted (does not consume an additional distinct device slot).
    """
    licence = get_active_licence_for_user(db, user_id, for_update=True)
    if licence is None:
        return

    current_time = now or datetime.now(UTC)
    active_devices = set(
        db.execute(
            select(distinct(UserSession.device_identifier)).where(
                UserSession.user_account_id == user_id,
                UserSession.ended_at.is_(None),
                UserSession.expires_at > current_time,
            )
        )
        .scalars()
        .all()
    )
    if (
        device_identifier not in active_devices
        and len(active_devices) >= licence.max_devices_per_user
    ):
        raise ForbiddenError(
            "Maximum number of active devices reached for this licence",
            code="device_limit_reached",
        )


def is_device_revoked(db: Session, user_id: int, device_identifier: str) -> bool:
    """Return True if the user's registered device has been explicitly revoked."""
    revoked_at = db.execute(
        select(RegisteredDevice.revoked_at).where(
            RegisteredDevice.user_account_id == user_id,
            RegisteredDevice.device_identifier == device_identifier,
        )
    ).scalar_one_or_none()
    return revoked_at is not None


def ensure_device_allowed_and_register(
    db: Session,
    user_id: int,
    device_identifier: str,
    device_name: str | None = None,
) -> RegisteredDevice:
    """Verify device is not revoked and register it on first login."""
    device = db.execute(
        select(RegisteredDevice).where(
            RegisteredDevice.user_account_id == user_id,
            RegisteredDevice.device_identifier == device_identifier,
        )
    ).scalar_one_or_none()

    if device is not None:
        if device.revoked_at is not None:
            raise ForbiddenError("This device has been revoked", code="device_revoked")
        if device_name and not device.device_name:
            device.device_name = device_name
        return device

    device = RegisteredDevice(
        user_account_id=user_id,
        device_identifier=device_identifier,
        device_name=device_name,
        registered_at=datetime.now(UTC),
        created_by=user_id,
    )
    if _dialect_supports_for_update(db):
        try:
            # Savepoint preserves the outer transaction and FOR UPDATE licence lock on PostgreSQL.
            with db.begin_nested():
                db.add(device)
                db.flush()
        except IntegrityError:
            existing = db.execute(
                select(RegisteredDevice).where(
                    RegisteredDevice.user_account_id == user_id,
                    RegisteredDevice.device_identifier == device_identifier,
                )
            ).scalar_one_or_none()
            if existing is None:
                raise
            if existing.revoked_at is not None:
                raise ForbiddenError(
                    "This device has been revoked",
                    code="device_revoked",
                ) from None
            return existing
    else:
        db.add(device)
        db.flush()
    return device


def record_session_revocation(
    db: Session,
    *,
    session_id: int,
    revoked_by: int | None,
    reason_code: str,
) -> SessionRevocation:
    """Append a revocation record to licensing.session_revocation."""
    event = SessionRevocation(
        user_session_id=session_id,
        revoked_by=revoked_by,
        reason_code=reason_code,
        revoked_at=datetime.now(UTC),
        created_by=revoked_by,
    )
    db.add(event)
    return event


# --- Phase E: Licensing CRUD, Seat Allocation, Usage, Validation & Devices ---


def list_licences(
    db: Session,
    *,
    status: str | None = None,
    subscription_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Licence], int]:
    """List licences with optional filtering and deterministic ordering."""
    stmt = select(Licence)
    if status is not None:
        stmt = stmt.where(Licence.status == status)
    if subscription_id is not None:
        stmt = stmt.where(Licence.subscription_id == subscription_id)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    items = list(
        db.execute(stmt.order_by(Licence.id.desc()).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    return items, total


def get_licence_or_404(
    db: Session,
    licence_id: int,
    *,
    for_update: bool = False,
) -> Licence:
    """Fetch a licence row, locking with FOR UPDATE on PostgreSQL when requested."""
    if not for_update:
        licence = db.get(Licence, licence_id)
    else:
        stmt = (
            select(Licence)
            .where(Licence.id == licence_id)
            .execution_options(populate_existing=True)
        )
        if _dialect_supports_for_update(db):
            stmt = stmt.with_for_update()
        licence = db.execute(stmt).scalar_one_or_none()
    if licence is None:
        raise NotFoundError("Licence not found", code="licence_not_found")
    return licence


def create_licence(
    db: Session,
    *,
    subscription_id: int,
    max_users: int,
    max_devices_per_user: int,
    status: str = "active",
    actor_user_id: int,
) -> Licence:
    """Create a licence record with transactional audit logging."""
    if status not in LICENCE_STATUS_VALUES:
        raise BadRequestError(f"Invalid licence status '{status}'", code="invalid_status")
    if max_users <= 0 or max_devices_per_user <= 0:
        raise BadRequestError(
            "max_users and max_devices_per_user must be positive",
            code="invalid_limits",
        )

    licence = Licence(
        subscription_id=subscription_id,
        max_users=max_users,
        max_devices_per_user=max_devices_per_user,
        status=status,
        created_by=actor_user_id,
        updated_by=actor_user_id,
    )
    db.add(licence)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="licensing.licence.created",
        entity_schema="licensing",
        entity_table="licence",
        entity_id=licence.id,
        after_data=snapshot_model(licence, _LICENCE_FIELDS),
    )
    db.commit()
    db.refresh(licence)
    return licence


def update_licence(
    db: Session,
    licence_id: int,
    *,
    max_users: int | None = None,
    max_devices_per_user: int | None = None,
    actor_user_id: int,
) -> Licence:
    """Update licence seat/device limits (blocks shrinking below current active seat count)."""
    licence = get_licence_or_404(db, licence_id, for_update=True)
    before = snapshot_model(licence, _LICENCE_FIELDS)
    changed = False

    if max_users is not None and max_users != licence.max_users:
        if max_users <= 0:
            raise BadRequestError("max_users must be positive", code="invalid_limits")
        active_seats = int(
            db.execute(
                select(func.count(SeatAllocation.id)).where(
                    SeatAllocation.licence_id == licence.id,
                    SeatAllocation.released_at.is_(None),
                )
            ).scalar_one()
        )
        if max_users < active_seats:
            raise ConflictError(
                f"Cannot reduce max_users ({max_users}) below active seats ({active_seats})",
                code="seats_in_use",
            )
        licence.max_users = max_users
        changed = True

    if max_devices_per_user is not None and max_devices_per_user != licence.max_devices_per_user:
        if max_devices_per_user <= 0:
            raise BadRequestError("max_devices_per_user must be positive", code="invalid_limits")
        licence.max_devices_per_user = max_devices_per_user
        changed = True

    if not changed:
        return licence

    licence.updated_at = datetime.now(UTC)
    licence.updated_by = actor_user_id
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="licensing.licence.updated",
        entity_schema="licensing",
        entity_table="licence",
        entity_id=licence.id,
        before_data=before,
        after_data=snapshot_model(licence, _LICENCE_FIELDS),
    )
    db.commit()
    db.refresh(licence)
    return licence


def transition_licence_status(
    db: Session,
    licence_id: int,
    *,
    status: str,
    actor_user_id: int,
    reason_code: str | None = None,
) -> Licence:
    """Transition licence status respecting explicit lifecycle transitions."""
    licence = get_licence_or_404(db, licence_id, for_update=True)
    if status not in LICENCE_STATUS_VALUES:
        raise BadRequestError(f"Invalid licence status '{status}'", code="invalid_status")
    if status == licence.status:
        return licence

    allowed = ALLOWED_LICENCE_STATUS_TRANSITIONS.get(licence.status, frozenset())
    if status not in allowed:
        raise ConflictError(
            f"Transition from '{licence.status}' to '{status}' is not allowed",
            code="invalid_status_transition",
        )

    before = snapshot_model(licence, _LICENCE_FIELDS)
    licence.status = status
    licence.updated_at = datetime.now(UTC)
    licence.updated_by = actor_user_id
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="licensing.licence.status_updated",
        entity_schema="licensing",
        entity_table="licence",
        entity_id=licence.id,
        before_data=before,
        after_data=snapshot_model(licence, _LICENCE_FIELDS),
        reason_code=reason_code,
    )
    db.commit()
    db.refresh(licence)
    return licence


def allocate_seat(
    db: Session,
    licence_id: int,
    *,
    user_account_id: int,
    actor_user_id: int,
) -> SeatAllocation:
    """Allocate a seat atomically under row lock, enforcing `max_users`."""
    licence = get_licence_or_404(db, licence_id, for_update=True)
    if licence.status != "active":
        raise ConflictError(
            f"Cannot allocate seat on licence with status '{licence.status}'",
            code="licence_inactive",
        )
    user = db.get(UserAccount, user_account_id)
    if user is None or user.deleted_at is not None:
        raise NotFoundError("User not found", code="user_not_found")

    existing_user_seat = db.execute(
        select(SeatAllocation).where(
            SeatAllocation.user_account_id == user_account_id,
            SeatAllocation.released_at.is_(None),
        )
    ).scalar_one_or_none()
    if existing_user_seat is not None:
        raise ConflictError(
            "User already holds an active licence seat",
            code="seat_already_allocated",
        )

    active_count = int(
        db.execute(
            select(func.count(SeatAllocation.id)).where(
                SeatAllocation.licence_id == licence.id,
                SeatAllocation.released_at.is_(None),
            )
        ).scalar_one()
    )
    if active_count >= licence.max_users:
        raise ConflictError(
            "No remaining seats available on this licence",
            code="seat_limit_reached",
        )

    now = datetime.now(UTC)
    seat = SeatAllocation(
        licence_id=licence.id,
        user_account_id=user_account_id,
        allocated_at=now,
        allocated_by=actor_user_id,
        created_by=actor_user_id,
        updated_by=actor_user_id,
    )
    db.add(seat)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError(
            "Seat allocation conflicted with an active seat or licence limit",
            code="seat_allocation_conflict",
        ) from None
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="licensing.seat.allocated",
        entity_schema="licensing",
        entity_table="seat_allocation",
        entity_id=seat.id,
        after_data=snapshot_model(seat, _SEAT_FIELDS),
    )
    db.commit()
    db.refresh(seat)
    return seat


def release_seat(
    db: Session,
    licence_id: int,
    *,
    user_account_id: int,
    actor_user_id: int,
    reason_code: str | None = None,
) -> SeatAllocation:
    """Release a user's active seat on the specified licence."""
    get_licence_or_404(db, licence_id, for_update=True)
    seat = db.execute(
        select(SeatAllocation).where(
            SeatAllocation.licence_id == licence_id,
            SeatAllocation.user_account_id == user_account_id,
            SeatAllocation.released_at.is_(None),
        )
    ).scalar_one_or_none()
    if seat is None:
        raise NotFoundError("Active seat allocation not found", code="seat_not_found")

    before = snapshot_model(seat, _SEAT_FIELDS)
    now = datetime.now(UTC)
    seat.released_at = now
    seat.updated_at = now
    seat.updated_by = actor_user_id
    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="licensing.seat.released",
        entity_schema="licensing",
        entity_table="seat_allocation",
        entity_id=seat.id,
        before_data=before,
        after_data=snapshot_model(seat, _SEAT_FIELDS),
        reason_code=reason_code,
    )
    db.commit()
    db.refresh(seat)
    return seat


def get_licence_usage(db: Session, licence_id: int) -> dict[str, Any]:
    """Return real-time SQL aggregate seat & active device usage for a licence."""
    licence = get_licence_or_404(db, licence_id)
    now = datetime.now(UTC)

    active_seats = int(
        db.execute(
            select(func.count(SeatAllocation.id)).where(
                SeatAllocation.licence_id == licence.id,
                SeatAllocation.released_at.is_(None),
            )
        ).scalar_one()
    )
    historical_seats = int(
        db.execute(
            select(func.count(SeatAllocation.id)).where(
                SeatAllocation.licence_id == licence.id,
            )
        ).scalar_one()
    )
    seated_user_ids_subq = select(SeatAllocation.user_account_id).where(
        SeatAllocation.licence_id == licence.id,
        SeatAllocation.released_at.is_(None),
    )
    active_sessions = int(
        db.execute(
            select(func.count(UserSession.id)).where(
                UserSession.user_account_id.in_(seated_user_ids_subq),
                UserSession.ended_at.is_(None),
                UserSession.expires_at > now,
            )
        ).scalar_one()
    )
    return {
        "licence_id": licence.id,
        "subscription_id": licence.subscription_id,
        "status": licence.status,
        "max_users": licence.max_users,
        "max_devices_per_user": licence.max_devices_per_user,
        "active_seats": active_seats,
        "remaining_seats": max(0, licence.max_users - active_seats),
        "historical_seats": historical_seats,
        "active_sessions": active_sessions,
    }


def validate_user_licence(
    db: Session,
    user_id: int,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate a user's current licence entitlement and device headroom."""
    current = now or datetime.now(UTC)
    licence = get_active_licence_for_user(db, user_id)
    if licence is None:
        return {
            "user_account_id": user_id,
            "has_licence": False,
            "valid": True,
            "licence_id": None,
            "status": None,
            "max_devices_per_user": None,
            "active_devices": 0,
            "remaining_devices": None,
        }
    active_devices = int(
        db.execute(
            select(func.count(distinct(UserSession.device_identifier))).where(
                UserSession.user_account_id == user_id,
                UserSession.ended_at.is_(None),
                UserSession.expires_at > current,
            )
        ).scalar_one()
    )
    return {
        "user_account_id": user_id,
        "has_licence": True,
        "valid": licence.status == "active" and active_devices <= licence.max_devices_per_user,
        "licence_id": licence.id,
        "status": licence.status,
        "max_devices_per_user": licence.max_devices_per_user,
        "active_devices": active_devices,
        "remaining_devices": max(0, licence.max_devices_per_user - active_devices),
    }


def list_devices(
    db: Session,
    *,
    user_account_id: int | None = None,
    include_revoked: bool = True,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RegisteredDevice], int]:
    """List registered devices for self-service or global administration."""
    stmt = select(RegisteredDevice)
    if user_account_id is not None:
        stmt = stmt.where(RegisteredDevice.user_account_id == user_account_id)
    if not include_revoked:
        stmt = stmt.where(RegisteredDevice.revoked_at.is_(None))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    items = list(
        db.execute(
            stmt.order_by(RegisteredDevice.registered_at.desc(), RegisteredDevice.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def revoke_device(
    db: Session,
    device_id: int,
    *,
    actor_user_id: int,
    reason_code: str = "device_revoked",
    enforce_owner_id: int | None = None,
) -> tuple[RegisteredDevice, int]:
    """Revoke a registered device, terminate its active sessions, and audit atomically.

    When `enforce_owner_id` is supplied (self-service caller), non-owned devices
    return 404 identically to missing devices to prevent device enumeration.
    """
    device = db.get(RegisteredDevice, device_id)
    if device is None or (
        enforce_owner_id is not None and device.user_account_id != enforce_owner_id
    ):
        raise NotFoundError("Device not found", code="device_not_found")
    if device.revoked_at is not None:
        return device, 0

    now = datetime.now(UTC)
    before = snapshot_model(device, _DEVICE_FIELDS)
    device.revoked_at = now
    device.revoked_by = actor_user_id
    device.updated_at = now
    device.updated_by = actor_user_id

    open_sessions = (
        db.execute(
            select(UserSession).where(
                UserSession.user_account_id == device.user_account_id,
                UserSession.device_identifier == device.device_identifier,
                UserSession.ended_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for sess in open_sessions:
        sess.ended_at = now
        sess.end_reason = reason_code[:50]
        sess.last_activity_at = now
        sess.updated_by = actor_user_id
        record_session_revocation(
            db,
            session_id=sess.id,
            revoked_by=actor_user_id,
            reason_code=reason_code[:80],
        )

    db.flush()
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code="licensing.device.revoked",
        entity_schema="licensing",
        entity_table="registered_device",
        entity_id=device.id,
        before_data=before,
        after_data={
            **snapshot_model(device, _DEVICE_FIELDS),
            "sessions_revoked": len(open_sessions),
        },
        reason_code=reason_code,
    )
    db.commit()
    db.refresh(device)
    return device, len(open_sessions)


def list_login_attempts(
    db: Session,
    *,
    user_account_id: int | None = None,
    success: bool | None = None,
    ip_address: str | None = None,
    since: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[LoginAttempt], int]:
    """Read-only paginated listing of `licensing.login_attempt` security records."""
    stmt = select(LoginAttempt)
    if user_account_id is not None:
        stmt = stmt.where(LoginAttempt.user_account_id == user_account_id)
    if success is not None:
        stmt = stmt.where(LoginAttempt.success.is_(success))
    if ip_address is not None:
        stmt = stmt.where(LoginAttempt.ip_address == ip_address)
    if since is not None:
        stmt = stmt.where(LoginAttempt.attempted_at >= since)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    items = list(
        db.execute(
            stmt.order_by(LoginAttempt.attempted_at.desc(), LoginAttempt.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total

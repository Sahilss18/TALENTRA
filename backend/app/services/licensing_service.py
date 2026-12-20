"""Licensing, registered-device, login-attempt, and session-revocation services."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import distinct, select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError
from app.models.identity import UserSession
from app.models.licensing import (
    Licence,
    LoginAttempt,
    RegisteredDevice,
    SeatAllocation,
    SessionRevocation,
)


def _dialect_supports_for_update(db: Session) -> bool:
    bind = db.get_bind()
    return bind.dialect.name == "postgresql"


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
    db.add(device)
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

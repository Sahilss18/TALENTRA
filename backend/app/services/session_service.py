"""Session lifecycle, refresh-token rotation, and revocation services."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError
from app.core.tokens import (
    generate_refresh_token,
    hash_refresh_token,
    verify_refresh_token_hash,
)
from app.models.identity import UserAccount, UserSession
from app.services.licensing_service import is_device_revoked, record_session_revocation


def _as_utc(value: datetime) -> datetime:
    """Ensure datetime comparison works uniformly on PostgreSQL (tz-aware) and SQLite (naive)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _supports_for_update(db: Session) -> bool:
    return db.get_bind().dialect.name == "postgresql"


def create_session(
    db: Session,
    *,
    user_account_id: int,
    device_identifier: str,
    ip_address: str | None,
    user_agent: str | None,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[UserSession, str]:
    """Create a new identity.user_session row storing only the hashed refresh token."""
    current = now or datetime.now(UTC)
    expires_at = current + timedelta(days=settings.refresh_token_expire_days)
    raw_refresh = generate_refresh_token()
    token_hash = hash_refresh_token(raw_refresh)

    session = UserSession(
        user_account_id=user_account_id,
        device_identifier=device_identifier,
        refresh_token_hash=token_hash,
        started_at=current,
        last_activity_at=current,
        expires_at=expires_at,
        ip_address=ip_address,
        user_agent=user_agent,
        created_by=user_account_id,
    )
    db.add(session)
    db.flush()
    return session, raw_refresh


def get_active_session_by_id(
    db: Session,
    session_id: int,
    *,
    now: datetime | None = None,
) -> UserSession | None:
    """Return an active, unexpired UserSession by primary key."""
    current = now or datetime.now(UTC)
    session = db.get(UserSession, session_id)
    if session is None:
        return None
    if session.ended_at is not None or _as_utc(session.expires_at) <= current:
        return None
    return session


def revoke_session(
    db: Session,
    user_session: UserSession,
    *,
    actor_user_id: int | None,
    reason_code: str = "logout",
    record_revocation_event: bool = True,
    now: datetime | None = None,
) -> UserSession:
    """End a session idempotently and optionally append licensing.session_revocation."""
    if user_session.ended_at is not None:
        return user_session
    current = now or datetime.now(UTC)
    user_session.ended_at = current
    user_session.end_reason = reason_code[:50]
    user_session.last_activity_at = current
    user_session.updated_by = actor_user_id
    if record_revocation_event:
        record_session_revocation(
            db,
            session_id=user_session.id,
            revoked_by=actor_user_id,
            reason_code=reason_code[:80],
        )
    return user_session


def revoke_all_user_sessions(
    db: Session,
    user_id: int,
    *,
    actor_user_id: int | None,
    reason_code: str = "account_disabled",
    now: datetime | None = None,
) -> int:
    """Revoke every open session for a user (used when disabling or deleting accounts)."""
    open_sessions = (
        db.execute(
            select(UserSession).where(
                UserSession.user_account_id == user_id,
                UserSession.ended_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for user_session in open_sessions:
        revoke_session(
            db,
            user_session,
            actor_user_id=actor_user_id,
            reason_code=reason_code,
            now=now,
        )
    return len(open_sessions)


def rotate_refresh_token(
    db: Session,
    raw_refresh_token: str,
    *,
    now: datetime | None = None,
) -> tuple[UserSession, str, UserAccount]:
    """Atomically rotate a refresh token within the caller's DB transaction.

    Prevents concurrent replay using both `FOR UPDATE` (on PostgreSQL) and a
    compare-and-swap `UPDATE ... WHERE refresh_token_hash = :old_hash AND ended_at IS NULL`.
    """
    current = now or datetime.now(UTC)
    old_hash = hash_refresh_token(raw_refresh_token)

    stmt = select(UserSession).where(UserSession.refresh_token_hash == old_hash)
    if _supports_for_update(db):
        stmt = stmt.with_for_update()
    user_session = db.execute(stmt).scalar_one_or_none()

    if user_session is None or not verify_refresh_token_hash(
        raw_refresh_token, user_session.refresh_token_hash
    ):
        raise UnauthorizedError("Invalid refresh token", code="invalid_refresh_token")

    if user_session.ended_at is not None or _as_utc(user_session.expires_at) <= current:
        raise UnauthorizedError("Refresh token has expired or been revoked", code="session_ended")

    user = db.get(UserAccount, user_session.user_account_id)
    if user is None or user.deleted_at is not None or user.account_status != "active":
        revoke_all_user_sessions(
            db,
            user_session.user_account_id,
            actor_user_id=None,
            reason_code="account_inactive",
            now=current,
        )
        db.commit()
        raise UnauthorizedError("Account is not active", code="account_inactive")

    if is_device_revoked(db, user.id, user_session.device_identifier):
        revoke_session(
            db,
            user_session,
            actor_user_id=None,
            reason_code="device_revoked",
            now=current,
        )
        db.commit()
        raise UnauthorizedError("Device has been revoked", code="device_revoked")

    new_raw = generate_refresh_token()
    new_hash = hash_refresh_token(new_raw)

    # Atomic compare-and-swap guarantees only one concurrent refresh can win.
    result = cast(
        CursorResult[Any],
        db.execute(
            update(UserSession)
            .where(
                UserSession.id == user_session.id,
                UserSession.refresh_token_hash == old_hash,
                UserSession.ended_at.is_(None),
                UserSession.expires_at > current,
            )
            .values(
                refresh_token_hash=new_hash,
                last_activity_at=current,
                updated_at=current,
            )
            .execution_options(synchronize_session=False)
        ),
    )
    if result.rowcount != 1:
        raise UnauthorizedError("Refresh token was already used", code="refresh_token_reused")

    db.refresh(user_session)
    return user_session, new_raw, user


def list_user_sessions(
    db: Session,
    user_id: int,
    *,
    active_only: bool = True,
    now: datetime | None = None,
) -> list[UserSession]:
    """List a user's sessions ordered by most recent activity."""
    stmt = select(UserSession).where(UserSession.user_account_id == user_id)
    if active_only:
        current = now or datetime.now(UTC)
        stmt = stmt.where(UserSession.ended_at.is_(None), UserSession.expires_at > current)
    stmt = stmt.order_by(UserSession.last_activity_at.desc(), UserSession.id.desc())
    return list(db.execute(stmt).scalars().all())

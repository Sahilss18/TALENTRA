"""Single-use hashed auth-token service (`identity.auth_token`, migration `0002`).

Uses SHA-256 hex digests, constant-time comparison, expiration, revocation of
prior unused tokens for the same `(user, purpose)`, and atomic compare-and-swap
consumption to prevent replay. Raises HTTP 503 if migration `0002` has not yet
been applied to the database.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast

from sqlalchemy import CursorResult, inspect, update
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceUnavailableError, UnauthorizedError
from app.models.extensions import AuthToken

TokenPurpose = Literal["email_verification", "password_reset"]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def extension_table_exists(db: Session, schema: str, table_name: str) -> bool:
    """Check whether an optional migration-0002 table exists on the active connection."""
    bind = db.get_bind()
    inspector = inspect(db.connection())
    translate_map = bind.get_execution_options().get("schema_translate_map") or {}
    effective_schema = translate_map.get(schema, schema) if schema in translate_map else schema
    if effective_schema is None:
        return bool(inspector.has_table(table_name))
    try:
        return bool(inspector.has_table(table_name, schema=effective_schema))
    except NotImplementedError:
        return bool(inspector.has_table(table_name))


def require_auth_token_table(db: Session) -> None:
    """Fail cleanly with 503 when `identity.auth_token` is not migrated yet."""
    if not extension_table_exists(db, "identity", "auth_token"):
        raise ServiceUnavailableError(
            "Token lifecycle requires database migration 0002 (identity.auth_token)",
            code="migration_required",
        )


def hash_one_time_token(raw_token: str) -> str:
    """Return lowercase SHA-256 hex digest of a high-entropy one-time token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_one_time_token() -> str:
    """Generate a URL-safe 256-bit random token."""
    return secrets.token_urlsafe(32)


def issue_auth_token(
    db: Session,
    *,
    user_account_id: int,
    purpose: TokenPurpose,
    expires_in: timedelta,
    requested_ip: str | None = None,
    now: datetime | None = None,
) -> tuple[AuthToken, str]:
    """Revoke prior unused tokens for `(user, purpose)` and issue a fresh token."""
    require_auth_token_table(db)
    current = now or datetime.now(UTC)

    # Invalidate previously issued unconsumed tokens of the same purpose.
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_account_id == user_account_id,
            AuthToken.token_purpose == purpose,
            AuthToken.consumed_at.is_(None),
            AuthToken.revoked_at.is_(None),
        )
        .values(revoked_at=current, updated_at=current, updated_by=user_account_id)
        .execution_options(synchronize_session=False)
    )

    raw_token = generate_one_time_token()
    token_hash = hash_one_time_token(raw_token)
    row = AuthToken(
        user_account_id=user_account_id,
        token_purpose=purpose,
        token_hash=token_hash,
        expires_at=current + expires_in,
        requested_ip=requested_ip,
        created_by=user_account_id,
        updated_by=user_account_id,
    )
    db.add(row)
    db.flush()
    return row, raw_token


def consume_auth_token(
    db: Session,
    *,
    raw_token: str,
    purpose: TokenPurpose,
    now: datetime | None = None,
) -> AuthToken:
    """Atomically consume a single-use token, rejecting expired/revoked/replayed tokens."""
    require_auth_token_table(db)
    current = now or datetime.now(UTC)
    token_hash = hash_one_time_token(raw_token)

    from sqlalchemy import select

    stmt = select(AuthToken).where(
        AuthToken.token_hash == token_hash,
        AuthToken.token_purpose == purpose,
    )
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    row = db.execute(stmt).scalar_one_or_none()

    if row is None or not hmac.compare_digest(row.token_hash, token_hash):
        raise UnauthorizedError("Invalid or expired token", code="invalid_token")

    if row.consumed_at is not None:
        raise UnauthorizedError("Token has already been used", code="token_already_used")
    if row.revoked_at is not None:
        raise UnauthorizedError("Token has been revoked", code="token_revoked")
    if _as_utc(row.expires_at) <= current:
        raise UnauthorizedError("Token has expired", code="token_expired")

    result = cast(
        CursorResult[Any],
        db.execute(
            update(AuthToken)
            .where(
                AuthToken.id == row.id,
                AuthToken.token_hash == token_hash,
                AuthToken.token_purpose == purpose,
                AuthToken.consumed_at.is_(None),
                AuthToken.revoked_at.is_(None),
                AuthToken.expires_at > current,
            )
            .values(consumed_at=current, updated_at=current)
            .execution_options(synchronize_session=False)
        ),
    )
    if result.rowcount != 1:
        raise UnauthorizedError("Token has already been used", code="token_already_used")

    db.refresh(row)
    return row

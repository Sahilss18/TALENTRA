"""SQLAlchemy 2.0 ORM models for proposed additive Member 1 extension tables.

These tables DO NOT yet exist in the live Neon PostgreSQL database. They are
created by Alembic revision `0002_member1_security_and_lifecycle.py` and are
deliberately registered on `ExtensionsBase` (separate from `app.database.base.Base`)
so that:
  - `Base.metadata` continues to reflect strictly the 28 live Neon tables owned
    by Member 1 (preserving Phase 2 inventory accuracy).
  - Extension-dependent services remain testable on isolated SQLite/PostgreSQL
    databases and degrade cleanly with HTTP 503 if migration `0002` has not yet
    been applied.

Do NOT call `ExtensionsBase.metadata.create_all()` against Neon.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID as PyUUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    MetaData,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.database.base import NAMING_CONVENTION
from app.database.mixins import IdentityPKMixin


class ExtensionsBase(DeclarativeBase):
    """Declarative base for additive Member 1 tables pending migration `0002`."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _ExtensionAuditMixin:
    """Section 14A audit columns without cross-MetaData ForeignKey objects.

    Avoids `NoReferencedTableError` during `Session.flush()` because
    `identity.user_account` lives on `app.database.base.Base.metadata`.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    created_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    updated_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class AuthToken(IdentityPKMixin, _ExtensionAuditMixin, ExtensionsBase):
    """Single-use, hashed authentication tokens (email verification & password reset).

    Stores ONLY a SHA-256 hex digest (`token_hash`). Raw tokens are never persisted
    or returned in production API responses.
    """

    __tablename__ = "auth_token"
    __table_args__ = (
        CheckConstraint(
            "token_purpose IN ('email_verification','password_reset')",
            name="token_purpose_valid",
        ),
        Index("idx_auth_token_user_purpose", "user_account_id", "token_purpose"),
        {"schema": "identity"},
    )

    user_account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    token_purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_ip: Mapped[str | None] = mapped_column(INET, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<AuthToken id={self.id!r} user_account_id={self.user_account_id!r} "
            f"purpose={self.token_purpose!r}>"
        )


class OrganisationInvitation(IdentityPKMixin, _ExtensionAuditMixin, ExtensionsBase):
    """Single-use, hashed organisation membership invitation."""

    __tablename__ = "organisation_invitation"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','accepted','rejected','revoked','expired')",
            name="status_valid",
        ),
        Index("idx_org_invitation_org_email", "organisation_id", "invitee_email"),
        {"schema": "identity"},
    )

    organisation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    invitee_email: Mapped[str] = mapped_column(String(254), nullable=False)
    role_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'pending'"),
        default="pending",
    )
    invited_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    accepted_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<OrganisationInvitation id={self.id!r} org_id={self.organisation_id!r} "
            f"status={self.status!r}>"
        )


class SystemErrorLog(IdentityPKMixin, _ExtensionAuditMixin, ExtensionsBase):
    """Structured, redacted application error log table (migration `0002`)."""

    __tablename__ = "system_error"
    __table_args__ = (
        Index("idx_system_error_occurred", "occurred_at"),
        Index("idx_system_error_correlation", "correlation_id"),
        {"schema": "identity"},
    )

    correlation_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    severity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'ERROR'"),
        default="ERROR",
    )
    error_code: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    route: Mapped[str | None] = mapped_column(String(255), nullable=True)
    http_method: Mapped[str | None] = mapped_column(String(10), nullable=True)
    actor_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    organisation_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    context_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
        default=dict,
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


__all__ = [
    "AuthToken",
    "ExtensionsBase",
    "OrganisationInvitation",
    "SystemErrorLog",
]

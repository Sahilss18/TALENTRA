"""SQLAlchemy 2.0 ORM models for the `licensing` schema (5 tables)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import AuditColumnsMixin, IdentityPKMixin

if TYPE_CHECKING:
    from app.models.identity import UserAccount, UserSession

SCHEMA = "licensing"


class Licence(IdentityPKMixin, AuditColumnsMixin, Base):
    """Subscription licence defining max seats and devices per user.

    Note: `subscription_id` references `billing.subscription(id)` owned by Member 4.
    No ORM relationship is declared to Subscription yet.
    """

    __tablename__ = "licence"
    __table_args__ = (
        CheckConstraint("max_users > 0", name="max_users_positive"),
        CheckConstraint("max_devices_per_user > 0", name="max_devices_positive"),
        {"schema": SCHEMA},
    )

    subscription_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        info={
            "deferred_fk": {
                "target": "billing.subscription.id",
                "ondelete": "RESTRICT",
            }
        },
    )
    max_users: Mapped[int] = mapped_column(Integer, nullable=False)
    max_devices_per_user: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        server_default=text("'active'"),
        default="active",
    )

    seat_allocations: Mapped[list[SeatAllocation]] = relationship(back_populates="licence")


class SeatAllocation(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "seat_allocation"
    __table_args__ = (
        Index(
            "uq_active_seat_user",
            "licence_id",
            "user_account_id",
            unique=True,
            postgresql_where=text("released_at IS NULL"),
        ),
        Index(
            "uq_active_user_licence_seat",
            "user_account_id",
            unique=True,
            postgresql_where=text("released_at IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    licence_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("licensing.licence.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="RESTRICT"),
        nullable=False,
    )
    allocated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    allocated_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="SET NULL"),
        nullable=True,
    )

    licence: Mapped[Licence] = relationship(back_populates="seat_allocations")
    user_account: Mapped[UserAccount] = relationship(foreign_keys=[user_account_id])
    allocator: Mapped[UserAccount | None] = relationship(foreign_keys=[allocated_by])


class RegisteredDevice(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "registered_device"
    __table_args__ = (
        UniqueConstraint("user_account_id", "device_identifier"),
        {"schema": SCHEMA},
    )

    user_account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    device_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    device_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="SET NULL"),
        nullable=True,
    )

    user_account: Mapped[UserAccount] = relationship(foreign_keys=[user_account_id])
    revoker: Mapped[UserAccount | None] = relationship(foreign_keys=[revoked_by])


class LoginAttempt(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "login_attempt"
    __table_args__ = {"schema": SCHEMA}

    user_account_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="SET NULL"),
        nullable=True,
    )
    device_identifier: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)

    user_account: Mapped[UserAccount | None] = relationship(foreign_keys=[user_account_id])


class SessionRevocation(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "session_revocation"
    __table_args__ = {"schema": SCHEMA}

    user_session_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_session.id", ondelete="RESTRICT"),
        nullable=False,
    )
    revoked_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user_session: Mapped[UserSession] = relationship(foreign_keys=[user_session_id])
    revoker: Mapped[UserAccount | None] = relationship(foreign_keys=[revoked_by])


__all__ = [
    "Licence",
    "LoginAttempt",
    "RegisteredDevice",
    "SeatAllocation",
    "SessionRevocation",
]

"""SQLAlchemy 2.0 ORM models for the `identity` schema (11 tables)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID as PyUUID

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    desc,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import (
    AuditColumnsMixin,
    IdentityPKMixin,
    ImmutableMixin,
    SoftDeleteMixin,
)

if TYPE_CHECKING:
    from app.models.master import Language

SCHEMA = "identity"


class UserAccount(IdentityPKMixin, AuditColumnsMixin, SoftDeleteMixin, Base):
    __tablename__ = "user_account"
    __table_args__ = (
        CheckConstraint(
            "account_status IN ('pending','active','suspended','closed')",
            name="account_status_valid",
        ),
        CheckConstraint(
            r"phone_e164 IS NULL OR phone_e164 ~ '^\+[1-9][0-9]{7,14}$'",
            name="phone_e164_format",
        ),
        {"schema": SCHEMA},
    )

    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    phone_e164: Mapped[str | None] = mapped_column(String(16), nullable=True)
    phone_country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    account_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        server_default=text("'pending'"),
        default="pending",
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    preferred_language_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("master.language.id", ondelete="SET NULL"),
        nullable=True,
    )

    preferred_language: Mapped[Language | None] = relationship(
        foreign_keys=[preferred_language_id],
    )
    credentials: Mapped[list[Credential]] = relationship(
        back_populates="user_account",
        foreign_keys="Credential.user_account_id",
        cascade="all, delete-orphan",
    )
    user_roles: Mapped[list[UserRole]] = relationship(
        back_populates="user_account",
        foreign_keys="UserRole.user_account_id",
        cascade="all, delete-orphan",
    )
    sessions: Mapped[list[UserSession]] = relationship(
        back_populates="user_account",
        foreign_keys="UserSession.user_account_id",
        cascade="all, delete-orphan",
    )


class Credential(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "credential"
    __table_args__ = (
        UniqueConstraint("user_account_id", "credential_type"),
        {"schema": SCHEMA},
    )

    user_account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    credential_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        server_default=text("'password'"),
        default="password",
    )
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user_account: Mapped[UserAccount] = relationship(
        back_populates="credentials",
        foreign_keys=[user_account_id],
    )

    def __repr__(self) -> str:
        return (
            f"<Credential id={self.id!r} user_account_id={self.user_account_id!r} "
            f"type={self.credential_type!r}>"
        )


class Role(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "role"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_system_role: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
        default=False,
    )

    role_permissions: Mapped[list[RolePermission]] = relationship(
        back_populates="role",
        cascade="all, delete-orphan",
    )
    user_roles: Mapped[list[UserRole]] = relationship(back_populates="role")


class Permission(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "permission"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)

    role_permissions: Mapped[list[RolePermission]] = relationship(
        back_populates="permission",
        cascade="all, delete-orphan",
    )


class RolePermission(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "role_permission"
    __table_args__ = (
        UniqueConstraint("role_id", "permission_id"),
        {"schema": SCHEMA},
    )

    role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.role.id", ondelete="CASCADE"),
        nullable=False,
    )
    permission_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.permission.id", ondelete="CASCADE"),
        nullable=False,
    )

    role: Mapped[Role] = relationship(back_populates="role_permissions")
    permission: Mapped[Permission] = relationship(back_populates="role_permissions")


class UserRole(IdentityPKMixin, AuditColumnsMixin, Base):
    """Maps a user to a role, optionally scoped to an organisation.

    Note: `organisation_id` references `organisation.organisation(id)` owned by Member 3.
    No ORM relationship is declared to Organisation yet to avoid coupling unmapped modules.
    """

    __tablename__ = "user_role"
    __table_args__ = (
        UniqueConstraint("user_account_id", "role_id", "organisation_id"),
        {"schema": SCHEMA},
    )

    user_account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    role_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.role.id", ondelete="RESTRICT"),
        nullable=False,
    )
    organisation_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
        info={
            "deferred_fk": {
                "target": "organisation.organisation.id",
                "ondelete": "CASCADE",
            }
        },
    )

    user_account: Mapped[UserAccount] = relationship(
        back_populates="user_roles",
        foreign_keys=[user_account_id],
    )
    role: Mapped[Role] = relationship(back_populates="user_roles")


class UserSession(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "user_session"
    __table_args__ = (
        CheckConstraint("expires_at > started_at", name="expires_after_start"),
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="ended_after_start",
        ),
        Index(
            "idx_user_session_active",
            "user_account_id",
            "expires_at",
            postgresql_where=text("ended_at IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    user_account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    device_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    refresh_token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    user_account: Mapped[UserAccount] = relationship(
        back_populates="sessions",
        foreign_keys=[user_account_id],
    )

    def __repr__(self) -> str:
        return (
            f"<UserSession id={self.id!r} user_account_id={self.user_account_id!r} "
            f"device={self.device_identifier!r}>"
        )


class ConsentRecord(IdentityPKMixin, AuditColumnsMixin, ImmutableMixin, Base):
    """Append-only consent event history (Decision 6)."""

    __tablename__ = "consent_record"
    __table_args__ = {"schema": SCHEMA}

    user_account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="RESTRICT"),
        nullable=False,
    )
    consent_type: Mapped[str] = mapped_column(String(80), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_ip: Mapped[str | None] = mapped_column(INET, nullable=True)
    consent_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb"),
        default=dict,
    )

    user_account: Mapped[UserAccount] = relationship(foreign_keys=[user_account_id])


class AuditEvent(IdentityPKMixin, AuditColumnsMixin, ImmutableMixin, Base):
    """Append-only audit trail guarded by DB trigger `trg_audit_event_immutable`."""

    __tablename__ = "audit_event"
    __table_args__ = (
        Index(
            "idx_audit_event_entity",
            "entity_schema",
            "entity_table",
            "entity_id",
            desc("occurred_at"),
        ),
        {"schema": SCHEMA},
    )

    actor_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="SET NULL"),
        nullable=True,
    )
    action_code: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_schema: Mapped[str] = mapped_column(String(63), nullable=False)
    entity_table: Mapped[str] = mapped_column(String(63), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    correlation_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(80), nullable=True)

    actor: Mapped[UserAccount | None] = relationship(foreign_keys=[actor_user_id])


class BlockEntry(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "block_entry"
    __table_args__ = (
        CheckConstraint("blocker_user_id <> blocked_user_id", name="no_self_block"),
        UniqueConstraint("blocker_user_id", "blocked_user_id"),
        {"schema": SCHEMA},
    )

    blocker_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    blocked_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    reason_code: Mapped[str | None] = mapped_column(String(80), nullable=True)

    blocker: Mapped[UserAccount] = relationship(foreign_keys=[blocker_user_id])
    blocked: Mapped[UserAccount] = relationship(foreign_keys=[blocked_user_id])


class CandidateOrganisationBlock(IdentityPKMixin, AuditColumnsMixin, Base):
    """Candidate-to-organisation block list.

    Cross-schema FKs reference `profile.candidate_profile(id)` (Member 2) and
    `organisation.organisation(id)` (Member 3). Relationships are deferred until
    those domain models are added.
    """

    __tablename__ = "candidate_organisation_block"
    __table_args__ = (
        UniqueConstraint("candidate_profile_id", "organisation_id"),
        {"schema": SCHEMA},
    )

    candidate_profile_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        info={
            "deferred_fk": {
                "target": "profile.candidate_profile.id",
                "ondelete": "CASCADE",
            }
        },
    )
    organisation_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        info={
            "deferred_fk": {
                "target": "organisation.organisation.id",
                "ondelete": "CASCADE",
            }
        },
    )
    reason_code: Mapped[str | None] = mapped_column(String(80), nullable=True)


__all__ = [
    "AuditEvent",
    "BlockEntry",
    "CandidateOrganisationBlock",
    "ConsentRecord",
    "Credential",
    "Permission",
    "Role",
    "RolePermission",
    "UserAccount",
    "UserRole",
    "UserSession",
]

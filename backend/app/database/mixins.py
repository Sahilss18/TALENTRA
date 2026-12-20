"""Reusable SQLAlchemy 2.0 mixins matching Talentra schema conventions."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Select, event, func
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.exceptions import ImmutableRecordError


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class IdentityPKMixin:
    """Surrogate BIGINT GENERATED ALWAYS AS IDENTITY primary key."""

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )


class AuditColumnsMixin:
    """Standard audit columns enforced across all 119 base tables by Section 14A.

    The reference SQL schema does NOT define an automatic updated_at trigger,
    so ORM updates automatically refresh `updated_at` via `onupdate=func.now()`.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    created_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    updated_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="SET NULL"),
        nullable=True,
    )


class SoftDeleteMixin:
    """Soft-delete column present on user_account, organisation, candidate_profile,
    resume, job_requirement, and community_post.
    """

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class ImmutableMixin:
    """Marker mixin for append-only tables guarded by DB triggers.

    Examples: identity.audit_event, billing.wallet_ledger,
    jobs.application_status_history, billing.profile_download_history,
    gig.gig_earnings_snapshot, transparency.decision_record, and
    consent event history (Decision 6).
    """


def active_only[T](stmt: Select[tuple[T]], model: type[SoftDeleteMixin]) -> Select[tuple[T]]:
    """Apply `deleted_at IS NULL` filter explicitly to a SELECT statement."""
    return stmt.where(model.deleted_at.is_(None))


def _block_immutable_mutations(session: Session, flush_context, instances) -> None:
    """Reject ORM UPDATE or DELETE operations on ImmutableMixin instances."""
    for obj in session.dirty:
        if isinstance(obj, ImmutableMixin) and session.is_modified(obj, include_collections=False):
            raise ImmutableRecordError(
                f"{obj.__class__.__name__} is append-only and cannot be updated"
            )
    for obj in session.deleted:
        if isinstance(obj, ImmutableMixin):
            raise ImmutableRecordError(
                f"{obj.__class__.__name__} is append-only and cannot be deleted"
            )


def install_immutability_guard(session_cls: type[Session] = Session) -> None:
    """Register the append-only flush guard idempotently."""
    if not event.contains(session_cls, "before_flush", _block_immutable_mutations):
        event.listen(session_cls, "before_flush", _block_immutable_mutations)

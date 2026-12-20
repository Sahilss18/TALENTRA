"""Shared integration contracts (Python Protocols) for Members 2, 3, and 4.

Members 2 (Candidate/AI), 3 (Organisation/Jobs/Matching/Transparency), and
4 (Gig/Sourcing/Billing/Notifications/Analytics) consume Member 1's shared
infrastructure through these stable interfaces instead of duplicating auth,
RBAC, audit, or licensing logic.

Concrete implementations live in:
  - `app.services.audit_service`
  - `app.services.security_event_service`
  - `app.services.rbac_service`
  - `app.services.licensing_service`
  - `app.services.org_access_service`
  - `app.services.email_service`
  - `app.api.deps`
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.identity import AuditEvent, UserAccount
from app.services.email_service import EmailDeliveryResult, EmailMessage


class AuditRecorderProtocol(Protocol):
    """Append an immutable, redacted audit event inside the caller's DB transaction."""

    def __call__(
        self,
        db: Session,
        *,
        actor_user_id: int | None,
        action_code: str,
        entity_schema: str,
        entity_table: str,
        entity_id: int | None = None,
        before_data: dict[str, Any] | None = None,
        after_data: dict[str, Any] | None = None,
        reason_code: str | None = None,
        ip_address: str | None = None,
        correlation_id: UUID | None = None,
    ) -> AuditEvent: ...


class SecurityEventRecorderProtocol(Protocol):
    """Append a security-categorized event inside the caller's DB transaction."""

    def __call__(
        self,
        db: Session,
        *,
        actor_user_id: int | None,
        event_code: str,
        entity_schema: str = "identity",
        entity_table: str = "user_account",
        entity_id: int | None = None,
        metadata: dict[str, Any] | None = None,
        reason_code: str | None = None,
        ip_address: str | None = None,
        correlation_id: UUID | None = None,
    ) -> AuditEvent: ...


class UserLookupProtocol(Protocol):
    """Safe user lookup interface (never returns password hashes or tokens)."""

    def get_active_user(self, db: Session, user_id: int) -> UserAccount | None: ...


class OrganisationAccessProtocol(Protocol):
    """Tenant-isolation and RBAC check interface shared across all domains."""

    def has_org_membership(
        self, db: Session, user_id: int, organisation_id: int
    ) -> bool: ...

    def has_org_permission(
        self,
        db: Session,
        user_id: int,
        permission_code: str,
        organisation_id: int,
    ) -> bool: ...

    def has_global_permission(
        self, db: Session, user_id: int, permission_code: str
    ) -> bool: ...


class LicenceValidatorProtocol(Protocol):
    """Read/enforcement contract for Member 1 licensing checks."""

    def validate_user_licence(
        self, db: Session, user_id: int, *, now: datetime | None = None
    ) -> dict[str, Any]: ...

    def enforce_device_capacity(
        self,
        db: Session,
        user_id: int,
        device_identifier: str,
        *,
        now: datetime | None = None,
    ) -> None: ...


class SubscriptionBoundaryProtocol(Protocol):
    """Integration boundary for Member 4 (`billing.subscription`) lifecycle hooks.

    Member 4 owns payment processing, invoices, wallets, and subscription plans.
    When a subscription is activated, resized, suspended, expired, or cancelled,
    Member 4 notifies Member 1 through this contract so `licensing.licence` stays
    in sync without coupling Member 1 to billing internals.
    """

    def on_subscription_activated(
        self,
        db: Session,
        *,
        subscription_id: int,
        max_users: int,
        max_devices_per_user: int,
        actor_user_id: int,
    ) -> int:
        """Create or activate a licence for `subscription_id`; return `licence_id`."""
        ...

    def on_subscription_status_changed(
        self,
        db: Session,
        *,
        subscription_id: int,
        new_licence_status: str,
        actor_user_id: int,
        reason_code: str | None = None,
    ) -> int:
        """Propagate suspension/expiry/revocation to linked licences; return count updated."""
        ...


class EmailProviderProtocol(Protocol):
    """Transactional email adapter contract."""

    def send(self, message: EmailMessage) -> EmailDeliveryResult: ...


class DefaultUserLookup:
    """Default safe implementation of `UserLookupProtocol`."""

    def get_active_user(self, db: Session, user_id: int) -> UserAccount | None:
        user = db.get(UserAccount, user_id)
        if user is None or user.deleted_at is not None or user.account_status != "active":
            return None
        return user


class DefaultOrganisationAccess:
    """Default implementation of `OrganisationAccessProtocol` over `rbac_service`."""

    def has_org_membership(
        self, db: Session, user_id: int, organisation_id: int
    ) -> bool:
        from app.services.rbac_service import has_org_role_assignment

        return has_org_role_assignment(db, user_id, organisation_id)

    def has_org_permission(
        self,
        db: Session,
        user_id: int,
        permission_code: str,
        organisation_id: int,
    ) -> bool:
        from app.services.rbac_service import has_permission

        return has_permission(
            db, user_id, permission_code, organisation_id=organisation_id
        )

    def has_global_permission(
        self, db: Session, user_id: int, permission_code: str
    ) -> bool:
        from app.services.rbac_service import has_global_permission as _has_global

        return _has_global(db, user_id, permission_code)


class DefaultSubscriptionBoundary:
    """Default `SubscriptionBoundaryProtocol` implementation over `licensing_service`."""

    def on_subscription_activated(
        self,
        db: Session,
        *,
        subscription_id: int,
        max_users: int,
        max_devices_per_user: int,
        actor_user_id: int,
    ) -> int:
        from app.services.licensing_service import create_licence

        licence = create_licence(
            db,
            subscription_id=subscription_id,
            max_users=max_users,
            max_devices_per_user=max_devices_per_user,
            status="active",
            actor_user_id=actor_user_id,
        )
        return licence.id

    def on_subscription_status_changed(
        self,
        db: Session,
        *,
        subscription_id: int,
        new_licence_status: str,
        actor_user_id: int,
        reason_code: str | None = None,
    ) -> int:
        from app.services.licensing_service import (
            list_licences,
            transition_licence_status,
        )

        licences, _ = list_licences(db, subscription_id=subscription_id, limit=200)
        updated = 0
        for lic in licences:
            if lic.status != new_licence_status:
                transition_licence_status(
                    db,
                    lic.id,
                    status=new_licence_status,
                    actor_user_id=actor_user_id,
                    reason_code=reason_code,
                )
                updated += 1
        return updated


__all__ = [
    "AuditRecorderProtocol",
    "DefaultOrganisationAccess",
    "DefaultSubscriptionBoundary",
    "DefaultUserLookup",
    "EmailProviderProtocol",
    "LicenceValidatorProtocol",
    "OrganisationAccessProtocol",
    "SecurityEventRecorderProtocol",
    "SubscriptionBoundaryProtocol",
    "UserLookupProtocol",
]

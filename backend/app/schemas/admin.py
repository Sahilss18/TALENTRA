"""Pydantic v2 schemas for administrative user and audit endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

AccountStatusValue = Literal["pending", "active", "suspended", "closed"]


class AuditEventResponse(BaseModel):
    """Read-only view of `identity.audit_event`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: int | None
    action_code: str
    entity_schema: str
    entity_table: str
    entity_id: int | None
    occurred_at: datetime
    ip_address: str | None
    correlation_id: UUID | None
    before_data: dict[str, Any] | None
    after_data: dict[str, Any] | None
    reason_code: str | None


class AdminUserResponse(BaseModel):
    """Safe administrative view of `identity.user_account` (no credentials/secrets)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str
    phone_e164: str | None
    phone_country_code: str | None
    account_status: str
    email_verified_at: datetime | None
    phone_verified_at: datetime | None
    preferred_language_id: int | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class AdminUserStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_status: AccountStatusValue
    reason_code: str | None = Field(default=None, min_length=1, max_length=80)


class LoginAttemptResponse(BaseModel):
    """Read-only view of `licensing.login_attempt`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_account_id: int | None
    device_identifier: str | None
    attempted_at: datetime
    success: bool
    failure_reason: str | None
    ip_address: str | None


class AdminSessionResponse(BaseModel):
    """Cross-user administrative session DTO (never exposes refresh_token_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_account_id: int
    device_identifier: str
    started_at: datetime
    last_activity_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    end_reason: str | None
    ip_address: str | None


class DashboardUsersStats(BaseModel):
    total: int
    active: int
    pending: int
    suspended: int
    closed: int
    soft_deleted: int


class DashboardOrganisationsStats(BaseModel):
    organisations_with_members: int
    membership_role_assignments: int


class DashboardSessionsStats(BaseModel):
    total: int
    active: int


class DashboardDevicesStats(BaseModel):
    total: int
    active: int
    revoked: int


class DashboardLicencesStats(BaseModel):
    total: int
    by_status: dict[str, int]
    active_seats: int


class DashboardSecurityStats(BaseModel):
    failed_logins_total: int


class DashboardSummaryResponse(BaseModel):
    """Live SQL aggregate snapshot for the administration dashboard."""

    generated_at: datetime
    users: DashboardUsersStats
    organisations: DashboardOrganisationsStats
    sessions: DashboardSessionsStats
    devices: DashboardDevicesStats
    licences: DashboardLicencesStats
    security: DashboardSecurityStats
    recent_security_events: list[AuditEventResponse]
    recent_admin_actions: list[AuditEventResponse]

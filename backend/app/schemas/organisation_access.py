"""Pydantic v2 schemas for organisation membership, org-scoped roles, and invitations."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auth import normalize_email

InvitationStatusValue = Literal["pending", "accepted", "rejected", "revoked", "expired"]


class OrgMemberAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_account_id: int = Field(gt=0)
    role_code: str = Field(min_length=2, max_length=50)


class OrgMemberResponse(BaseModel):
    user_account_id: int
    email: str
    display_name: str
    account_status: str
    organisation_id: int
    roles: list[str]
    assignment_ids: list[int]


class OrgMemberDetailResponse(OrgMemberResponse):
    effective_permissions: list[str]


class OrgRoleAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_account_id: int = Field(gt=0)
    role_code: str = Field(min_length=2, max_length=50)


class OrgInvitationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invitee_email: str = Field(min_length=3, max_length=254)
    role_code: str = Field(min_length=2, max_length=50)

    @field_validator("invitee_email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return normalize_email(value)


class OrgInvitationResponse(BaseModel):
    """Safe invitation DTO (never exposes raw invitation tokens or hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    organisation_id: int
    invitee_email: str
    role_id: int
    role_code: str | None = None
    status: str
    invited_by: int | None
    accepted_by: int | None
    expires_at: datetime
    responded_at: datetime | None
    created_at: datetime
    email_delivery_configured: bool | None = None


class OrgInvitationTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=512)

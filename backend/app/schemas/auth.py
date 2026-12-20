"""Pydantic v2 schemas for authentication, sessions, and RBAC responses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import phonenumbers
from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.passwords import validate_password_strength

_E164_MAX_LEN = 16


def normalize_email(raw: str) -> str:
    """Validate syntax and normalize email address to lowercase."""
    cleaned = raw.strip().lower()
    try:
        info = validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValueError("Invalid email address") from exc
    return info.normalized.lower()


def normalize_phone_e164(raw: str | None) -> str | None:
    """Validate optional phone number in E.164 format matching DB CHECK constraint."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if not cleaned.startswith("+"):
        raise ValueError("Phone number must be in E.164 format starting with '+'")
    try:
        parsed = phonenumbers.parse(cleaned, None)
    except phonenumbers.NumberParseException as exc:
        raise ValueError("Invalid E.164 phone number") from exc
    if not phonenumbers.is_valid_number(parsed):
        raise ValueError("Invalid E.164 phone number")
    formatted = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    if len(formatted) > _E164_MAX_LEN:
        raise ValueError("Phone number exceeds maximum E.164 length")
    return formatted


@dataclass(frozen=True)
class AuthPrincipal:
    """Authenticated caller identity resolved server-side per request.

    SECURITY WARNING: `permissions` merges global permissions with permissions
    granted inside `active_org_id` for display/profile (`/auth/me`) ONLY.
    NEVER inspect `principal.permissions` directly for global authorization;
    always use `require_global_permissions()` or `has_global_permission()`.
    """

    user_id: int
    session_id: int
    email: str
    display_name: str
    active_org_id: int | None
    roles: frozenset[str]
    permissions: frozenset[str]


class RegisterRequest(BaseModel):
    """Self-registration payload.

    Explicitly excludes privileged fields (`account_status`, `role_id`, `organisation_id`)
    to prevent mass assignment and privilege escalation.
    """

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=150)
    phone_e164: str | None = Field(default=None, max_length=16)
    phone_country_code: str | None = Field(default=None, min_length=2, max_length=2)
    preferred_language_id: int | None = Field(default=None, gt=0)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("display_name cannot be blank")
        return cleaned

    @field_validator("phone_e164")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        return normalize_phone_e164(value)

    @field_validator("phone_country_code")
    @classmethod
    def _normalize_country_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if len(cleaned) != 2 or not cleaned.isalpha():
            raise ValueError("phone_country_code must be a 2-letter ISO code")
        return cleaned


class RegisterResponse(BaseModel):
    """Safe account registration response (never includes credentials or tokens)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str
    account_status: str
    created_at: datetime


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    device_identifier: str = Field(min_length=1, max_length=255)
    device_name: str | None = Field(default=None, max_length=150)
    organisation_id: int | None = Field(default=None, gt=0)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("device_identifier")
    @classmethod
    def _strip_device_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("device_identifier cannot be blank")
        return cleaned


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=20, max_length=512)


class RevokeSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: str = Field(default="user_revoked", min_length=1, max_length=80)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


class EmailVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=512)


class EmailActionRequest(BaseModel):
    """Generic email request used for resend-verification and forgot-password."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return normalize_email(value)


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=512)
    new_password: str = Field(min_length=1, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


class LifecycleMessageResponse(BaseModel):
    """Non-enumerating status message for account lifecycle actions."""

    message: str
    email_delivery_configured: bool | None = None


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    session_id: int


class UserMeResponse(BaseModel):
    """Authenticated user profile DTO (excludes password hashes and raw tokens)."""

    id: int
    email: str
    display_name: str
    phone_e164: str | None
    phone_country_code: str | None
    account_status: str
    email_verified_at: datetime | None
    phone_verified_at: datetime | None
    preferred_language_id: int | None
    active_org_id: int | None
    roles: list[str]
    permissions: list[str]
    created_at: datetime


class SessionResponse(BaseModel):
    """Safe session representation (never exposes refresh_token_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    device_identifier: str
    started_at: datetime
    last_activity_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    end_reason: str | None
    ip_address: str | None

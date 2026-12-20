"""Pydantic v2 schemas for licensing, seat allocation, and device management."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LicenceStatusValue = Literal["active", "suspended", "expired", "revoked"]


class LicenceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subscription_id: int = Field(gt=0)
    max_users: int = Field(gt=0)
    max_devices_per_user: int = Field(gt=0)
    status: LicenceStatusValue = "active"


class LicenceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_users: int | None = Field(default=None, gt=0)
    max_devices_per_user: int | None = Field(default=None, gt=0)


class LicenceStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: LicenceStatusValue
    reason_code: str | None = Field(default=None, min_length=1, max_length=80)


class LicenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subscription_id: int
    max_users: int
    max_devices_per_user: int
    status: str
    created_at: datetime
    updated_at: datetime


class SeatAllocateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_account_id: int = Field(gt=0)


class SeatReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_account_id: int = Field(gt=0)
    reason_code: str | None = Field(default="seat_released", min_length=1, max_length=80)


class SeatAllocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    licence_id: int
    user_account_id: int
    allocated_at: datetime
    released_at: datetime | None
    allocated_by: int | None


class LicenceUsageResponse(BaseModel):
    licence_id: int
    subscription_id: int
    status: str
    max_users: int
    max_devices_per_user: int
    active_seats: int
    remaining_seats: int
    historical_seats: int
    active_sessions: int


class LicenceValidationResponse(BaseModel):
    user_account_id: int
    has_licence: bool
    valid: bool
    licence_id: int | None
    status: str | None
    max_devices_per_user: int | None
    active_devices: int
    remaining_devices: int | None


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_account_id: int
    device_identifier: str
    device_name: str | None
    registered_at: datetime
    revoked_at: datetime | None
    revoked_by: int | None


class DeviceRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: str = Field(default="device_revoked", min_length=1, max_length=80)


class DeviceRevokeResponse(BaseModel):
    device: DeviceResponse
    sessions_revoked: int

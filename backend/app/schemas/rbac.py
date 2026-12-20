"""Pydantic v2 schemas for RBAC administration and bootstrap reporting."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PermissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    description: str | None
    scope: str = "custom"
    is_system: bool = False


class RoleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=50, pattern=r"^[a-z][a-z0-9_:-]{1,49}$")
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name cannot be blank")
        return cleaned


class RoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name cannot be blank")
        return cleaned


class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    is_system_role: bool
    created_at: datetime
    updated_at: datetime


class RoleDetailResponse(RoleResponse):
    permissions: list[PermissionResponse]


class RolePermissionAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permission_code: str = Field(min_length=1, max_length=100)


class UserRoleAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_code: str = Field(min_length=1, max_length=50)
    organisation_id: int | None = Field(default=None, gt=0)


class UserRoleResponse(BaseModel):
    id: int
    user_account_id: int
    role_id: int
    role_code: str
    role_name: str
    is_system_role: bool
    organisation_id: int | None
    created_at: datetime


class UserEffectiveRolesResponse(BaseModel):
    user_account_id: int
    organisation_id: int | None
    assignments: list[UserRoleResponse]
    global_permissions: list[str]
    effective_permissions: list[str]


class RbacBootstrapSummary(BaseModel):
    dry_run: bool
    permissions_created: list[str]
    permissions_existing: int
    roles_created: list[str]
    roles_existing: int
    role_permissions_created: int
    role_permissions_existing: int
    conflicts: list[str]

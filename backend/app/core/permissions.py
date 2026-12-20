"""Canonical RBAC permission catalogue and system role definitions for Member 1.

These constants correspond verbatim to `identity.permission.code` rows and are
enforced exclusively through `app.api.deps.require_global_permissions` and
`app.api.deps.require_permissions`. No roles or permissions are inserted
automatically during application startup; use `backend/scripts/bootstrap_rbac.py`
explicitly with `--apply`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PermissionScope = Literal["global", "organisation", "both"]

# --- Existing Member 1 canonical permission codes ---
PERM_MASTER_WRITE = "master:write"
PERM_AUDIT_READ = "audit:read"
PERM_USER_READ = "user:read"
PERM_USER_MANAGE = "user:manage"
PERM_SESSION_READ = "session:read"
PERM_SESSION_REVOKE = "session:revoke"

# --- Expanded Member 1 permission codes ---
PERM_ROLE_READ = "role:read"
PERM_ROLE_MANAGE = "role:manage"
PERM_ROLE_ASSIGN = "role:assign"
PERM_DEVICE_READ = "device:read"
PERM_DEVICE_MANAGE = "device:manage"
PERM_LICENCE_READ = "licence:read"
PERM_LICENCE_MANAGE = "licence:manage"
PERM_DASHBOARD_READ = "dashboard:read"
PERM_SECURITY_EVENT_READ = "security_event:read"
PERM_ORG_MEMBER_READ = "org:member_read"
PERM_ORG_MEMBER_MANAGE = "org:member_manage"


@dataclass(frozen=True)
class PermissionSpec:
    """Declarative specification for a canonical platform permission."""

    code: str
    description: str
    scope: PermissionScope
    is_system: bool = True


@dataclass(frozen=True)
class RoleSpec:
    """Declarative specification for a canonical system role."""

    code: str
    name: str
    scope: Literal["global", "organisation"]
    permission_codes: tuple[str, ...]
    is_system_role: bool = True


PERMISSION_CATALOG: tuple[PermissionSpec, ...] = (
    # Global platform permissions
    PermissionSpec(
        code=PERM_MASTER_WRITE,
        description="Create, update, deactivate, or delete master-data records and translations.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_AUDIT_READ,
        description="Read platform-wide immutable audit events.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_USER_READ,
        description="List and inspect platform user accounts.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_USER_MANAGE,
        description="Manage user account status lifecycle and soft deletion globally.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_SESSION_READ,
        description="View active or historical sessions across platform users.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_SESSION_REVOKE,
        description="Revoke active sessions across platform users.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_ROLE_MANAGE,
        description="Create, update, and configure permissions on custom RBAC roles.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_DEVICE_READ,
        description="List and inspect registered devices across platform users.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_DEVICE_MANAGE,
        description="Revoke registered devices and associated sessions globally.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_LICENCE_MANAGE,
        description="Create, update, transition, and manage seat allocations for licences.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_DASHBOARD_READ,
        description="Access platform-wide administrative dashboard aggregates.",
        scope="global",
    ),
    PermissionSpec(
        code=PERM_SECURITY_EVENT_READ,
        description="Inspect platform security events and authentication login attempts.",
        scope="global",
    ),
    # Shared (global or organisation-scoped) permissions
    PermissionSpec(
        code=PERM_ROLE_READ,
        description="List roles and inspect role-permission assignments.",
        scope="both",
    ),
    PermissionSpec(
        code=PERM_ROLE_ASSIGN,
        description=(
            "Assign or revoke roles. Global holders manage global/org roles; "
            "organisation holders may manage only non-system org-scoped roles in their org."
        ),
        scope="both",
    ),
    PermissionSpec(
        code=PERM_LICENCE_READ,
        description="View licence metadata, seat allocations, and usage counts.",
        scope="both",
    ),
    PermissionSpec(
        code=PERM_ORG_MEMBER_READ,
        description="List and inspect members and role assignments within an organisation.",
        scope="both",
    ),
    PermissionSpec(
        code=PERM_ORG_MEMBER_MANAGE,
        description="Add, invite, update roles for, or remove members within an organisation.",
        scope="both",
    ),
)

PERMISSION_BY_CODE: dict[str, PermissionSpec] = {spec.code: spec for spec in PERMISSION_CATALOG}

GLOBAL_ONLY_PERMISSIONS: frozenset[str] = frozenset(
    spec.code for spec in PERMISSION_CATALOG if spec.scope == "global"
)

ORG_ASSIGNABLE_PERMISSIONS: frozenset[str] = frozenset(
    spec.code for spec in PERMISSION_CATALOG if spec.scope in {"organisation", "both"}
)

ALL_CANONICAL_PERMISSIONS: tuple[str, ...] = tuple(spec.code for spec in PERMISSION_CATALOG)

# Canonical system roles mapped from Hackathon Docket actors.
CANONICAL_SYSTEM_ROLES: tuple[RoleSpec, ...] = (
    RoleSpec(
        code="super_admin",
        name="Super Administrator",
        scope="global",
        permission_codes=ALL_CANONICAL_PERMISSIONS,
    ),
    RoleSpec(
        code="platform_admin",
        name="Platform Administrator",
        scope="global",
        permission_codes=(
            PERM_MASTER_WRITE,
            PERM_AUDIT_READ,
            PERM_USER_READ,
            PERM_USER_MANAGE,
            PERM_SESSION_READ,
            PERM_SESSION_REVOKE,
            PERM_ROLE_READ,
            PERM_DEVICE_READ,
            PERM_DEVICE_MANAGE,
            PERM_LICENCE_READ,
            PERM_DASHBOARD_READ,
            PERM_SECURITY_EVENT_READ,
            PERM_ORG_MEMBER_READ,
        ),
    ),
    RoleSpec(
        code="account_admin",
        name="Organisation Account Administrator",
        scope="organisation",
        permission_codes=(
            PERM_ROLE_READ,
            PERM_ROLE_ASSIGN,
            PERM_LICENCE_READ,
            PERM_ORG_MEMBER_READ,
            PERM_ORG_MEMBER_MANAGE,
        ),
    ),
    RoleSpec(code="employer", name="Employer", scope="organisation", permission_codes=()),
    RoleSpec(code="recruiter", name="Recruiter", scope="organisation", permission_codes=()),
    RoleSpec(code="candidate", name="Candidate", scope="global", permission_codes=()),
    RoleSpec(code="consultant", name="Consultant", scope="global", permission_codes=()),
    RoleSpec(
        code="placement_officer",
        name="Placement Officer",
        scope="organisation",
        permission_codes=(),
    ),
    RoleSpec(code="guest", name="Guest", scope="global", permission_codes=()),
)

CANONICAL_ROLE_BY_CODE: dict[str, RoleSpec] = {spec.code: spec for spec in CANONICAL_SYSTEM_ROLES}


def is_org_safe_permission(permission_code: str) -> bool:
    """Return True only if a permission is allowed inside organisation-scoped roles."""
    return permission_code in ORG_ASSIGNABLE_PERMISSIONS

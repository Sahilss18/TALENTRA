"""Canonical RBAC permission code constants for Member 1 modules.

These strings correspond to `identity.permission.code` rows and are enforced
exclusively through the existing `app.api.deps.require_permissions` system.
No default roles or permission rows are inserted automatically by app code.
"""

PERM_MASTER_WRITE = "master:write"
PERM_AUDIT_READ = "audit:read"
PERM_USER_READ = "user:read"
PERM_USER_MANAGE = "user:manage"
PERM_SESSION_READ = "session:read"
PERM_SESSION_REVOKE = "session:revoke"

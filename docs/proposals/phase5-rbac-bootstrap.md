# Phase 5: Canonical RBAC Catalogue, Bootstrap & Role Administration

## Status
Implemented (uncommitted on `feature/member-1-backend`; bootstrap CLI has NOT been executed against Neon).

## Canonical Permission Catalogue (`backend/app/core/permissions.py`)
17 canonical permissions with explicit scope classifications (`global`, `organisation`, `both`):

| Code | Scope | Purpose |
| --- | --- | --- |
| `master:write` | global | Create/update/deactivate master data and translations |
| `audit:read` | global | Inspect immutable `identity.audit_event` |
| `user:read` | global | List/view user accounts |
| `user:manage` | global | Change account status & soft-delete users |
| `session:read` | global | List cross-user sessions |
| `session:revoke` | global | Revoke other users' sessions |
| `role:read` | global | Inspect roles, permissions & user assignments |
| `role:manage` | global | Create/update custom roles and modify their permissions |
| `role:assign` | global | Assign/revoke global and org-scoped user roles |
| `device:read` | global | List cross-user registered devices |
| `device:manage` | global | Revoke registered devices across users |
| `licence:read` | global | View licences, usage & user entitlement |
| `licence:manage` | global | Create/update licences, transition status, manage seats |
| `dashboard:read` | global | View administrative SQL aggregate dashboard |
| `security_event:read` | global | Query security events & login attempts |
| `org:member_read` | both | View organisation members & role assignments |
| `org:member_manage` | both | Manage organisation members, roles & invitations |

9 canonical system roles (`CANONICAL_SYSTEM_ROLES`) are seeded idempotently:
`super_admin`, `platform_admin`, `account_admin`, `employer`, `recruiter`, `candidate`, `consultant`, `placement_officer`, `guest`.

## Idempotent Bootstrap CLI (`backend/scripts/bootstrap_rbac.py`)
- Preserves custom roles and unknown existing permissions (never deletes rows).
- Detects conflicting roles (`is_system_role=False` on a canonical role code) and duplicate global `user_role` rows (`organisation_id IS NULL`).
- Supports `--dry-run` (executes inside a transaction and rolls back).
- Never assigns privileged roles during `sync`; explicit `grant-platform-admin` requires `--apply` and `BOOTSTRAP_CONFIRM_ENV=<APP_ENV>` on staging/production.

```powershell
# Preview changes (no writes committed)
python backend/scripts/bootstrap_rbac.py sync --dry-run

# Apply canonical permissions and system roles
python backend/scripts/bootstrap_rbac.py sync --apply

# Explicitly grant an initial platform admin role after user registration
python backend/scripts/bootstrap_rbac.py grant-platform-admin --email admin@example.com --role super_admin --apply
```

## RBAC Administration Endpoints (`/api/v1/admin/rbac/*`)
All endpoints enforce `require_global_permissions(...)` (`user_role.organisation_id IS NULL`).

| Method | Path | Permission |
| --- | --- | --- |
| GET | `/api/v1/admin/rbac/permissions` | `role:read` |
| GET | `/api/v1/admin/rbac/roles` | `role:read` |
| GET | `/api/v1/admin/rbac/roles/{role_id}` | `role:read` |
| POST | `/api/v1/admin/rbac/roles` | `role:manage` |
| PATCH | `/api/v1/admin/rbac/roles/{role_id}` | `role:manage` |
| GET | `/api/v1/admin/rbac/roles/{role_id}/permissions` | `role:read` |
| POST | `/api/v1/admin/rbac/roles/{role_id}/permissions` | `role:manage` |
| DELETE | `/api/v1/admin/rbac/roles/{role_id}/permissions/{permission_id}` | `role:manage` |
| GET | `/api/v1/admin/rbac/users/{user_id}/roles` | `role:read` |
| POST | `/api/v1/admin/rbac/users/{user_id}/roles` | `role:assign` |
| DELETE | `/api/v1/admin/rbac/users/{user_id}/roles/{user_role_id}` | `role:assign` |

## Security Controls
- Acquires `acquire_global_admin_lock(db)` (`pg_advisory_xact_lock`) FIRST on all mutating RBAC operations.
- System roles (`is_system_role=True`) cannot be edited or have permissions changed via API.
- Privilege-escalation guard: actors cannot grant permissions they do not globally hold.
- Global-only permissions cannot be assigned at organisation scope.
- Self-promotion (`target_user_id == actor_user_id`) is blocked.
- Last active global `user:manage` admin cannot be removed via user deactivation, role revocation, or permission removal.
- All mutations append transactional `identity.audit_event` rows.

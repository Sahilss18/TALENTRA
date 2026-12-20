# Phase 7: Organisation Membership & Access Control Foundations

## Status
Implemented on `feature/member-1-backend`.
- **Ownership boundary:** Member 1 owns identity/RBAC organisation membership (`identity.user_role` with `organisation_id IS NOT NULL`) and invitations (`identity.organisation_invitation`, migration `0002`). Member 3 owns `organisation.organisation` profiles, jobs, applications, and recruitment logic.
- **Invitation persistence requires migration `0002`** (returns HTTP `503` `migration_required` if unmigrated).

## Endpoints (`/api/v1/organisations/*`)
All `{org_id}` routes use `require_permissions(..., org_id_param="org_id")`, failing closed with `403` when `org_id` is missing/invalid or when the caller lacks permission in that specific organisation.

| Method | Path | Permission | Scope |
| --- | --- | --- | --- |
| GET | `/api/v1/organisations/{org_id}/members` | `org:member_read` | org or global |
| GET | `/api/v1/organisations/{org_id}/members/{user_id}` | `org:member_read` | org or global |
| POST | `/api/v1/organisations/{org_id}/members` | `org:member_manage` | org or global |
| DELETE | `/api/v1/organisations/{org_id}/members/{user_id}` | `org:member_manage` | org or global |
| GET | `/api/v1/organisations/{org_id}/roles` | `org:member_read` | org or global |
| POST | `/api/v1/organisations/{org_id}/roles` | `org:member_manage` | org or global |
| DELETE | `/api/v1/organisations/{org_id}/members/{user_id}/roles/{user_role_id}` | `org:member_manage` | org or global |
| POST | `/api/v1/organisations/{org_id}/invitations` | `org:member_manage` | org or global (`0002`) |
| GET | `/api/v1/organisations/{org_id}/invitations` | `org:member_read` | org or global (`0002`) |
| DELETE | `/api/v1/organisations/{org_id}/invitations/{invitation_id}` | `org:member_manage` | org or global (`0002`) |
| POST | `/api/v1/organisations/invitations/accept` | Bearer JWT | invitee email match (`0002`) |
| POST | `/api/v1/organisations/invitations/reject` | Bearer JWT | invitee email match (`0002`) |

## Tenant Isolation & Security
- Global-only permissions cannot be assigned at organisation scope.
- Org admins cannot assign roles containing permissions exceeding their own org permissions.
- Org admins cannot remove their own membership via API (prevents self-lockout).
- Invitation tokens are SHA-256 hashed at rest, single-use (atomic CAS update), expiring, and never returned in API responses.
- Accepting/rejecting checks that `invitation.invitee_email` matches `principal.email`.
- PostgreSQL Row-Level Security (RLS) is **intentionally not enabled** yet because pooled PgBouncer connections require explicit per-transaction `SET LOCAL` context across all Member 2/3/4 modules first.

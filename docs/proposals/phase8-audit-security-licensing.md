# Phase 8: Audit, Security Events, Dashboard & Licensing

## Status
Implemented on `feature/member-1-backend`. All metrics use live SQL aggregates (zero hardcoded values).

## New Administrative & Security Endpoints
All `/api/v1/admin/*` routes enforce `require_global_permissions(...)`.

| Method | Path | Permission |
| --- | --- | --- |
| GET | `/api/v1/admin/dashboard` | `dashboard:read` |
| GET | `/api/v1/admin/security-events` | `security_event:read` |
| GET | `/api/v1/admin/login-attempts` | `security_event:read` |
| GET | `/api/v1/admin/sessions` | `session:read` |
| GET | `/api/v1/admin/devices` | `device:read` |
| POST | `/api/v1/admin/devices/{device_id}/revoke` | `device:manage` |
| DELETE | `/api/v1/admin/users/{user_id}?reason_code=...` | `user:manage` |

## Self-Service Device Endpoints
| Method | Path | Auth |
| --- | --- | --- |
| GET | `/api/v1/devices` | Bearer JWT (own devices only) |
| POST | `/api/v1/devices/{device_id}/revoke` | Bearer JWT (returns `404` for other users' devices) |

## Licensing Administration Endpoints (`/api/v1/admin/licences/*`)
| Method | Path | Permission |
| --- | --- | --- |
| GET | `/api/v1/admin/licences` | `licence:read` |
| POST | `/api/v1/admin/licences` | `licence:manage` |
| GET | `/api/v1/admin/licences/validate/user/{user_id}` | `licence:read` |
| GET | `/api/v1/admin/licences/{licence_id}` | `licence:read` |
| PATCH | `/api/v1/admin/licences/{licence_id}` | `licence:manage` |
| PATCH | `/api/v1/admin/licences/{licence_id}/status` | `licence:manage` |
| GET | `/api/v1/admin/licences/{licence_id}/usage` | `licence:read` |
| POST | `/api/v1/admin/licences/{licence_id}/seats` | `licence:manage` |
| POST | `/api/v1/admin/licences/{licence_id}/seats/release` | `licence:manage` |

## Licensing Lifecycle & Seat Rules
- Status transitions: `active` <-> `suspended`; both can transition to terminal `expired` or `revoked`.
- `max_users` cannot be reduced below currently active seats.
- Seat allocation locks the licence row (`FOR UPDATE` on PostgreSQL) and blocks exceeding `max_users`.
- Device revocation immediately terminates all active sessions on that device and writes `licensing.session_revocation` + `identity.audit_event`.
- Master-data parity note: `master.currency` and `master.timezone` do **not** exist as dedicated tables in the live Neon schema; use `master.lookup_type` / `master.lookup_value` (now exposed via `GET /lookup-types/{id}` and `GET /lookup-values/{id}` as well).

## Subscription Boundary (`Member 4`)
Member 4 owns `billing.subscription`, invoices, payments, and wallets. When subscription status changes, Member 4 calls `SubscriptionBoundaryProtocol` (`DefaultSubscriptionBoundary` in `app/core/contracts.py`) so `licensing.licence` stays synchronized without coupling billing internals into Member 1.

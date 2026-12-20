# Phase 6: Account Lifecycle Management

## Status
Implemented on `feature/member-1-backend`.
- **Works on live schema today:** login lockout (`licensing.login_attempt`), `POST /api/v1/auth/change-password`, account status lifecycle & soft-delete.
- **Requires migration `0002` (`identity.auth_token`) before live use:** email verification & password reset routes (return clean HTTP `503` `migration_required` until migrated).
- **External dependency not configured:** outbound SMTP/SES/Resend email delivery (defaults to `UnconfiguredEmailProvider`, returning `email_delivery_configured: false` without pretending mail was delivered).

## Endpoints (`/api/v1/auth/*`)
| Method | Path | Auth | Behavior |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/change-password` | Bearer JWT | Verifies current Argon2id password, rejects reuse, revokes all *other* active sessions, audits `auth.password.changed`. |
| POST | `/api/v1/auth/resend-verification` | Public | Anti-enumeration response; stores SHA-256 token hash only (`identity.auth_token`). Never returns raw token. |
| POST | `/api/v1/auth/verify-email` | Public | Atomic CAS consumption; stamps `email_verified_at`, transitions `pending` -> `active`, rejects replay/expiry. |
| POST | `/api/v1/auth/forgot-password` | Public | Anti-enumeration response; revokes prior unused reset tokens, stores SHA-256 hash. Never returns raw token. |
| POST | `/api/v1/auth/reset-password` | Public | Atomic CAS consumption; updates Argon2id hash, revokes **all** active sessions, audits `auth.password.reset_completed`. |

## Configuration (`backend/app/core/config.py`)
| Variable | Default | Description |
| --- | --- | --- |
| `AUTH_LOCKOUT_ENABLED` | `true` | Enable rolling-window failed-login lockout |
| `AUTH_LOCKOUT_MAX_ATTEMPTS` | `5` | Consecutive `invalid_credentials` failures before lockout |
| `AUTH_LOCKOUT_WINDOW_MINUTES` | `15` | Rolling lockout lookback window |
| `EMAIL_VERIFICATION_EXPIRE_HOURS` | `24` | Verification token TTL |
| `PASSWORD_RESET_EXPIRE_MINUTES` | `30` | Reset token TTL |

## Known Limitations
1. **Refresh-token post-rotation replay family revocation (requires migration `0003`):**
   - Live `identity.user_session` stores a single `refresh_token_hash` overwritten in place on rotation.
   - Migration `0002` adds nullable `token_family_id UUID`, and `session_service.py` now provides `has_token_family_column()`, `assign_token_family_id()`, and `revoke_session_family()`.
   - However, recognizing an **already rotated** old refresh token (post-rotation replay) cannot be implemented safely without retaining historical hashes. A proposed additive migration `0003` should introduce `identity.refresh_token_history(id, user_session_id, token_family_id, token_hash UNIQUE, rotated_at, expires_at)` rather than weakening rotation semantics or adding fragile workarounds.
2. **Email delivery:** Plug a real `EmailProvider` implementation (SMTP/SES/Resend) via `set_email_provider()` or FastAPI dependency override before production.
3. **IP-level rate limiting:** Distributed IP/route throttling awaits Redis integration (Member 4 / infra).

## Lockout Recovery Behavior
- Successful password resets emit an immutable `identity.audit_event` (`auth.password.reset_completed`, `after_data.lockout_cleared=true`, explicit microsecond `occurred_at`).
- `licensing_service.is_account_locked_out()` counts only failed `invalid_credentials` attempts strictly after the latest `last_success_at` or `auth.password.reset_completed` event, preserving 100% of historical `licensing.login_attempt` records untouched.

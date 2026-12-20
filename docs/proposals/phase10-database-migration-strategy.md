# Phase 10: Database & Alembic Migration Strategy

## Live Neon Baseline Summary (Verified Read-Only)
- PostgreSQL `18.7`, 14 schemas, 119 tables, 1,273 columns, 119 PKs, 440 FKs, 74 unique constraints, 21 explicit indexes, 1 view (`billing.wallet_balance`), 4 functions, 8 triggers.
- `ai.candidate_embedding.embedding` and `ai.job_embedding.embedding` use `vector(768)`.
- Zero real structural drift against `docs/reference/talentra-001_initial_schema.sql`.
- No `alembic_version` table exists on Neon yet.
- **Neon was NOT modified during this implementation.**

## Revision Chain (`database/migrations/versions/`)
1. `0001_baseline_existing_schema` (down_revision: `None`)
   - Empty no-op marker representing the verified existing Neon schema.
   - Never run `upgrade` expecting it to create the 119 initial tables on an empty DB.
2. `0002_member1_security_and_lifecycle` (down_revision: `0001_baseline_existing_schema`)
   - Strictly additive and reversible:
     - `identity.auth_token` (hashed single-use verification/reset tokens)
     - `identity.organisation_invitation` (hashed single-use org invitations)
     - `identity.system_error` (redacted structured application error logs)
     - `identity.audit_event.organisation_id` + partial index
     - `identity.user_session.token_family_id` + partial index
     - `licensing.login_attempt` indexes (`(user_account_id, attempted_at DESC)` and `(ip_address, attempted_at DESC)`)
     - Partial unique index `uq_user_role_global` on `identity.user_role (user_account_id, role_id) WHERE organisation_id IS NULL`
     - `licensing.enforce_seat_limit()` trigger expanded to `BEFORE INSERT OR UPDATE OF released_at, licence_id`

## Model Registry Split
- `app.database.base.Base.metadata`: strictly the **28 live Neon tables** owned by Member 1 (preserves Phase 2 accuracy).
- `app.models.extensions.ExtensionsBase.metadata`: the **3 new tables** created by migration `0002` (`auth_token`, `organisation_invitation`, `system_error`).

## Operator Rollout Order (Manual — After Team Review)
Run Alembic commands from inside `backend/` because `alembic.ini` uses `script_location = ../database/migrations`:

```powershell
Set-Location backend

# 1. Verify offline history & single head (no DB connection)
alembic -c alembic.ini heads
alembic -c alembic.ini history

# 2. Check for duplicate global user_role rows before 0002 unique index
python scripts/bootstrap_rbac.py sync --dry-run

# 3. After backup & approval, stamp baseline ONCE on existing Neon DB
alembic -c alembic.ini stamp 0001_baseline_existing_schema

# 4. Preview SQL offline before executing online
alembic -c alembic.ini upgrade 0002_member1_security_and_lifecycle --sql

# 5. Apply additive migration 0002 (uses DIRECT_DATABASE_URL automatically)
alembic -c alembic.ini upgrade head

# 6. Seed canonical permissions & system roles
python scripts/bootstrap_rbac.py sync --apply
```

## Contributing Migrations (Members 2, 3 & 4)
- Register new ORM models under `app/models/<domain>.py` and export them in `app/models/__init__.py` only after verifying live column types against Neon.
- Always branch revisions linearly from the current `alembic heads` revision (`0002_member1_security_and_lifecycle` or later).
- Use `DIRECT_DATABASE_URL` (non-pooled) for migrations; keep `DATABASE_URL` for pooled runtime traffic.
- Never drop existing tables, rename audit columns, or disable `trg_audit_event_immutable`.
- Never fix the 23 pre-existing duplicate FK constraints inside an unrelated feature migration.

## Known SQLite vs PostgreSQL Differences
- Advisory locks (`pg_advisory_xact_lock`) and `SELECT ... FOR UPDATE` are no-ops on SQLite unit tests. Concurrency tests on PostgreSQL must be run in CI or staging before production launch.

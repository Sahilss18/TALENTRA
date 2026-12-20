# Phase 1 Proposals (Not Yet Implemented)

This document captures approved **design proposals only**. None of the schema changes below have been written to Alembic migrations or applied to Neon. Review and approval are required before implementing migration `0002+`.

---

## 1. Proposed Table: `identity.auth_token`

### Problem
`docs/reference/talentra-001_initial_schema.sql` has no storage for single-use email verification, password reset, or invite/account-activation tokens. Refresh tokens are stored in `identity.user_session`, which should not be overloaded for one-time action tokens.

### Proposed Schema
```sql
CREATE TABLE identity.auth_token (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_account_id BIGINT NOT NULL REFERENCES identity.user_account(id) ON DELETE CASCADE,
  token_purpose VARCHAR(40) NOT NULL,
  token_hash CHAR(64) NOT NULL UNIQUE,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ,
  revoked_at TIMESTAMPTZ,
  requested_ip INET,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK (token_purpose IN ('email_verification', 'password_reset', 'account_activation')),
  CHECK (expires_at > created_at)
);
CREATE INDEX idx_auth_token_user_purpose
  ON identity.auth_token(user_account_id, token_purpose)
  WHERE used_at IS NULL AND revoked_at IS NULL;
```

### Security & Impact Notes
- Raw tokens are generated with `secrets.token_urlsafe(32)` and sent to the user; **only the SHA-256 hex digest** is stored in `token_hash`.
- Issuing a new token for `(user_account_id, token_purpose)` revokes prior unused tokens for that purpose.
- Consuming a token runs inside a transaction (`used_at IS NULL AND revoked_at IS NULL AND expires_at > now()`) and emits an `identity.audit_event`.
- Zero impact on existing tables (additive table only).

---

## 2. Proposed Column: `identity.audit_event.organisation_id`

### Problem
`identity.audit_event` records `entity_schema`, `entity_table`, and `entity_id`, but has no `organisation_id`. Organisation-scoped `account_admin` audit queries currently require expensive cross-table joins or JSONB inspection, and become fragile when entities are deleted or belong to multiple schemas (`jobs`, `sourcing`, `billing`, `organisation`).

### Proposed Change
```sql
ALTER TABLE identity.audit_event
  ADD COLUMN organisation_id BIGINT NULL
  REFERENCES organisation.organisation(id) ON DELETE SET NULL;

CREATE INDEX idx_audit_event_org_time
  ON identity.audit_event(organisation_id, occurred_at DESC)
  WHERE organisation_id IS NOT NULL;
```

### Impact & Migration Safety
- Nullable additive column: safe with zero downtime on existing rows (system/global events keep `organisation_id = NULL`).
- Immutability trigger (`trg_audit_event_immutable`) only fires on `UPDATE`/`DELETE`, so `ALTER TABLE ADD COLUMN` works safely without modifying existing rows.
- `AuditService.record(...)` will accept an optional `organisation_id: int | None`.
- **Open question:** Should existing historical `audit_event` rows be backfilled, or left `NULL`? Recommended: leave `NULL` (append-only principle).

---

## 3. Proposed Table: System Error Logging (`identity.system_error` or `ops.system_error`)

### Problem
Hackathon Docket Tier 1 explicitly requires *"Audit and error logging: audit trail of sensitive actions, system errors"*. The reference SQL schema includes `identity.audit_event` but has **no table for structured system errors**.

### Proposed Schema
```sql
-- Option A (minimal, no new schema): identity.system_error
-- Option B (cleaner separation):   ops.system_error
CREATE TABLE identity.system_error (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  correlation_id UUID,
  service_name VARCHAR(80) NOT NULL DEFAULT 'backend',
  severity VARCHAR(20) NOT NULL,
  error_code VARCHAR(100),
  error_type VARCHAR(150) NOT NULL,
  message_redacted TEXT NOT NULL,
  request_method VARCHAR(10),
  request_path VARCHAR(255),
  user_account_id BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  organisation_id BIGINT REFERENCES organisation.organisation(id) ON DELETE SET NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_by BIGINT REFERENCES identity.user_account(id) ON DELETE SET NULL,
  CHECK (severity IN ('warning', 'error', 'critical'))
);
CREATE INDEX idx_system_error_time ON identity.system_error(occurred_at DESC);
CREATE INDEX idx_system_error_correlation ON identity.system_error(correlation_id)
  WHERE correlation_id IS NOT NULL;
```

### Design & Security Notes
- **Never store** raw stack traces containing secrets, SQL bind parameters, Authorization headers, request bodies with PII, or passwords. Redact via `app.core.logging.redact_mapping`.
- Write errors in a **separate DB session** (never the rolled-back business transaction!) with a fallback to structured stdout logging if the DB is unavailable.
- Define a retention policy (e.g., 30–90 days purge or monthly partitioning at scale).
- **Decision needed:** `identity.system_error` (keeps 14 schemas) vs. new `ops.system_error` schema.

---

## 4. Proposed Defect-Fix Bundle (For Review Alongside `0002+`)

| Item | Current Reference SQL | Proposed Fix |
|---|---|---|
| `identity.user_role` duplicate system roles | `UNIQUE(user_account_id, role_id, organisation_id)` treats `NULL != NULL` | Add partial unique index `WHERE organisation_id IS NULL` (or `NULLS NOT DISTINCT`) |
| `identity.user_account.email` casing | `UNIQUE` without lowercase enforcement | Add `CHECK (email = lower(email))` (after confirming existing rows are lowercase) |
| `licensing.enforce_seat_limit()` | Trigger runs `BEFORE INSERT` only | Extend trigger to `BEFORE INSERT OR UPDATE OF released_at, licence_id` |
| `licensing.login_attempt` indexes | No indexes for rate-limit/audit queries | Add index on `(user_account_id, attempted_at DESC)` and `(ip_address, attempted_at DESC)` |
| `identity.user_account` duplicate FKs | `fk_user_created_by`/`updated_by` + Section 14A duplicates | Verify on Neon first; drop only the duplicate pair if confirmed |

---

## 5. Proposed `docker-compose.yml` SQL Mount Correction

In [docs/reference/docker-compose.yml](file:///d:/Actual%20Work/Code_Projects/TALENTRA/docs/reference/docker-compose.yml#L12-L13), line 13 currently reads:

```yaml
    volumes:
      - talentra_pgdata:/var/lib/postgresql/data
      - ../database/001_initial_schema.sql:/docker-entrypoint-initdb.d/001_initial_schema.sql:ro
```

**Problem:** `database/001_initial_schema.sql` does not exist. The canonical SQL file lives at `docs/reference/talentra-001_initial_schema.sql`.

**Proposed correction (choose one):**
1. **Option A (preferred if `docker-compose.yml` stays in `docs/reference/`):**
   ```yaml
      - ./talentra-001_initial_schema.sql:/docker-entrypoint-initdb.d/001_initial_schema.sql:ro
   ```
2. **Option B (preferred if `docker-compose.yml` is later promoted to repo root):**
   ```yaml
      - ./docs/reference/talentra-001_initial_schema.sql:/docker-entrypoint-initdb.d/001_initial_schema.sql:ro
   ```

No edit was applied to `docs/reference/docker-compose.yml` yet pending approval of Option A vs. Option B.

---

## 6. Approved Four-Member Ownership Summary (Reference)

- **Member 1:** Core backend infrastructure, Identity & Auth (`identity.*`), RBAC & Authorization, Administration, Master Data (`master.*`), Licensing foundation (`licensing.*`), shared DB/Alembic/audit infrastructure.
- **Member 2:** Candidate profiles (`profile.*`), Resume management, AI engine (`ai.*`), Resume parsing, Embeddings & AI assistance.
- **Member 3:** Organisation management (`organisation.*`), Jobs & applications (`jobs.*`), Recruiter platform, Ranking/matching integration, Transparent hiring decisions & appeals (`transparency.*`).
- **Member 4:** Gig marketplace (`gig.*`), Sourcing (`sourcing.*`), Billing & subscriptions (`billing.*`), Notifications & community (`comms.*`), Analytics (`analytics.*`).

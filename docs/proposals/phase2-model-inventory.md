# Phase 2 Model Inventory & Schema Discrepancy Report

**Source of Truth Verified:**
- Live Neon PostgreSQL `18.7 (fc890652)` read-only inspection saved to [neon-schema-drift-report.json](file:///d:/Actual%20Work/Code_Projects/TALENTRA/docs/proposals/neon-schema-drift-report.json) (`read_only_verified: true`).
- Reference SQL: [talentra-001_initial_schema.sql](file:///d:/Actual%20Work/Code_Projects/TALENTRA/docs/reference/talentra-001_initial_schema.sql).
- Architecture: [architecture.md](file:///d:/Actual%20Work/Code_Projects/TALENTRA/docs/reference/architecture.md).

---

## 1. Mapped Member 1 Models (28 Tables)

All 28 tables inherit `IdentityPKMixin` (`BIGINT GENERATED ALWAYS AS IDENTITY`) and `AuditColumnsMixin` (`created_at`, `created_by`, `updated_at`, `updated_by` matching Section 14A, verified present on all 119 live Neon tables).

### `master` (`backend/app/models/master.py` — 12 tables)
| Model | Table | Key Constraints / Notes |
|---|---|---|
| `Country` | `master.country` | `iso2` CHAR(2) UNIQUE, `iso3` CHAR(3) UNIQUE |
| `State` | `master.state` | FK `country_id` (RESTRICT), UNIQUE(`country_id`, `name`) |
| `City` | `master.city` | FK `state_id` (RESTRICT), UNIQUE(`state_id`, `name`), lat/lon `CHECK` |
| `Skill` | `master.skill` | `code` UNIQUE |
| `Qualification` | `master.qualification` | `code` UNIQUE |
| `Industry` | `master.industry` | `code` UNIQUE |
| `JobRole` | `master.job_role` | `code` UNIQUE, FK `industry_id` (SET NULL) |
| `Language` | `master.language` | `code` UNIQUE |
| `LookupType` | `master.lookup_type` | `code` UNIQUE |
| `LookupValue` | `master.lookup_value` | FK `lookup_type_id` (RESTRICT), UNIQUE(`lookup_type_id`, `code`) |
| `LookupValueTranslation` | `master.lookup_value_translation` | FK `lookup_value_id` (CASCADE), FK `language_id` (RESTRICT), UNIQUE(`lookup_value_id`, `language_id`) |
| `UiTranslation` | `master.ui_translation` | FK `language_id` (RESTRICT), UNIQUE(`translation_key`, `language_id`) |

### `identity` (`backend/app/models/identity.py` — 11 tables)
| Model | Table | Key Constraints / Notes |
|---|---|---|
| `UserAccount` | `identity.user_account` | `SoftDeleteMixin` (`deleted_at`), `email` UNIQUE, E.164 & status `CHECK`, FK `preferred_language_id` |
| `Credential` | `identity.credential` | FK `user_account_id` (CASCADE), UNIQUE(`user_account_id`, `credential_type`), `password_hash` omitted from `__repr__` |
| `Role` | `identity.role` | `code` UNIQUE |
| `Permission` | `identity.permission` | `code` UNIQUE |
| `RolePermission` | `identity.role_permission` | FK `role_id`/`permission_id` (CASCADE), UNIQUE(`role_id`, `permission_id`) |
| `UserRole` | `identity.user_role` | FK `user_account_id` (CASCADE), `role_id` (RESTRICT), **cross-schema FK** `organisation_id → organisation.organisation(id)` (CASCADE, no ORM relationship yet) |
| `UserSession` | `identity.user_session` | `INET`, `refresh_token_hash` UNIQUE (omitted from `__repr__`), partial index `idx_user_session_active` |
| `ConsentRecord` | `identity.consent_record` | `ImmutableMixin` (Decision 6 append-only), `INET`, `JSONB` mapped as `consent_metadata` (`"metadata"` DB column) |
| `AuditEvent` | `identity.audit_event` | `ImmutableMixin` (DB trigger `trg_audit_event_immutable`), `INET`, `UUID`, `JSONB`, index `idx_audit_event_entity` |
| `BlockEntry` | `identity.block_entry` | Two FKs to `user_account`, `no_self_block` `CHECK`, UNIQUE(`blocker_user_id`, `blocked_user_id`) |
| `CandidateOrganisationBlock` | `identity.candidate_organisation_block` | **Cross-schema FKs** to `profile.candidate_profile(id)` & `organisation.organisation(id)` (CASCADE, no ORM relationships yet) |

### `licensing` (`backend/app/models/licensing.py` — 5 tables)
| Model | Table | Key Constraints / Notes |
|---|---|---|
| `Licence` | `licensing.licence` | **Cross-schema FK** `subscription_id → billing.subscription(id)` (RESTRICT, no ORM relationship yet), positive `CHECK`s |
| `SeatAllocation` | `licensing.seat_allocation` | Partial unique indexes `uq_active_seat_user`, `uq_active_user_licence_seat` |
| `RegisteredDevice` | `licensing.registered_device` | FK `user_account_id` (CASCADE), `revoked_by` (SET NULL), UNIQUE(`user_account_id`, `device_identifier`) |
| `LoginAttempt` | `licensing.login_attempt` | `INET`, nullable `user_account_id` (SET NULL) |
| `SessionRevocation` | `licensing.session_revocation` | FK `user_session_id` (RESTRICT), `revoked_by` (SET NULL) |

**PostgreSQL `ENUM` check:** Live Neon defines **zero** native PostgreSQL `ENUM` types in the managed schemas; all status/type fields are `VARCHAR` with `CHECK` constraints where present.

---

## 2. Deferred Tables (91 Tables — Owned by Other Members)

| Owner | Schemas | Table Count |
|---|---|---|
| **Member 2** | `profile` (19), `ai` (7) | 26 |
| **Member 3** | `organisation` (6), `jobs` (12), `transparency` (5) | 23 |
| **Member 4** | `sourcing` (5), `gig` (10), `billing` (10), `comms` (9), `analytics` (5) | 39 |
| **Shared Platform** | `integration` (3) | 3 |
| **Total Deferred** | 11 schemas | **91** |

*(Also excluded from ORM tables: read-only view `billing.wallet_balance`.)*

### Cross-Schema FKs Pending Sibling Models (4 FKs)
1. `identity.user_role.organisation_id` → `organisation.organisation.id` (Member 3)
2. `identity.candidate_organisation_block.candidate_profile_id` → `profile.candidate_profile.id` (Member 2)
3. `identity.candidate_organisation_block.organisation_id` → `organisation.organisation.id` (Member 3)
4. `licensing.licence.subscription_id` → `billing.subscription.id` (Member 4)

All 4 cross-schema foreign keys are preserved as exact `BigInteger` columns with `column.info["deferred_fk"]` metadata (`target`, `ondelete`) **without** attaching unresolved `ForeignKey(...)` objects until Members 2/3/4 register their models in `Base.metadata`. This prevents SQLAlchemy `NoReferencedTableError` during `session.flush()` while PostgreSQL continues enforcing all 4 real FK constraints live on Neon. ORM `relationship()` attributes are similarly deferred.

---

## 3. Verified Live Neon Schema Discrepancies & Defects (Unchanged in Phase 2)

From [neon-schema-drift-report.json](file:///d:/Actual%20Work/Code_Projects/TALENTRA/docs/proposals/neon-schema-drift-report.json):

| Finding | Status / Resolution in Phase 2 |
|---|---|
| **190 `timestamp` vs `timestamptz` entries in drift report** | **Parser regex bug, NOT live drift.** All 190 timestamp columns on live Neon are `timestamptz`. `inspect_neon_schema.py`'s column-type regex matched `timestamp` before `timestamptz`. All Phase 2 models use `DateTime(timezone=True)` (`TIMESTAMPTZ`). |
| **`missing_in_live` / `extra_in_live` / `nullability` / non-TS types / PKs / FKs / uniques** | **0 real drift** across all 119 tables and 1,273 columns. |
| **`idx_job_published_deadline` definition mismatch** | Pure `pg_get_indexdef()` inner-parenthesis formatting (`WHERE (is_published = true) and(deleted_at is null)` vs. `WHERE is_published = true and deleted_at is null`). No real drift. |
| **Extra extension `plpgsql`** | Built-in PostgreSQL 18.7 extension; expected. |
| **23 duplicate FK signatures across 16 tables (live on Neon)** | Confirmed live (caused by Section 14A checking constraint name instead of column). Preserved untouched in Phase 2 per instructions; queued for future reviewed migration. |
| **`alembic_version` table absent on Neon** | Expected until baseline revision `0001` is explicitly approved and stamped. |
| **Zero RLS-enabled tables** | Expected; tenant context + RLS planned after pooler/transaction policy is finalized. |
| **Vector dimensions confirmed live** | `ai.candidate_embedding.embedding` = `vector(768)`, `ai.job_embedding.embedding` = `vector(768)`. |
| **Proposed schema enhancements NOT applied** | `identity.auth_token`, `identity.audit_event.organisation_id`, and `system_error` remain proposals only. |

# Talentra architecture

## Product scope
Complete job search and demand-management platform covering the eleven docket modules: Master Data; Profile; Jobs and Applications; Administration; Organisation and Account; Gig Marketplace; Licences, Seats, Devices and Sessions; Sourcing and Consultant Requests; Subscriptions, Wallet, Payments and Download History; Notifications, Preferences and Community; Analytics and Reporting Marts.

The AI matching, explainability, decision transparency, appeals and model governance capabilities are Talentra extensions layered across the docket modules.

## Runtime topology
- React/Vite/Tailwind portals: candidate, recruiter/employer, consultant, placement officer and admin.
- FastAPI modular monolith: authentication, RBAC, domain services, APIs and transaction boundaries.
- PostgreSQL + pgvector: system of record, relational constraints, vector retrieval and audit references.
- Redis + Celery: asynchronous resume parsing, embedding generation, alerts, analytics refresh and external reconciliation.
- Ollama: local chat and embedding inference.
- Cloud AI adapter: opt-in fallback for approved tasks only; never silently send personal data to cloud.
- Object storage: resume/document binaries; database stores storage keys and metadata, not large binary documents.

## Module ownership
| Module | Owner | Main entities |
|---|---|---|
| Master Data | Whole team | country, state, city, skill, qualification, industry, job_role, language, lookup_value, translations |
| Profile | Whole team | candidate_profile, candidate_contact, education, work_experience, candidate_skill, resume, resume_version, candidate_project, assessment, course_enrolment, profile history |
| Jobs and Applications | Whole team | job_requirement, job_position, job_skill, questionnaire, application, application_status_history, interview, offer, join_record |
| Administration | Member A | user_account, credential, role, permission, user_role, user_session, consent_record, audit_event, block_entry |
| Organisation and Account | Member B | organisation, organisation_location, organisation_identifier, verification_record, recruiter_mapping, account_admin |
| Gig Marketplace | Member C | gig_worker_profile, gig_service, gig_availability, gig_request, gig_application, gig_assignment, gig_handoff, gig_earnings_snapshot, gig_rating |
| Licences and Devices | Assigned member | licence, seat_allocation, registered_device, login_attempt, session_revocation |
| Sourcing and Consultant Requests | Assigned member | sourcing_request, consultant_request, sourcing_shortlist, outreach_batch, outreach_recipient |
| Subscriptions, Wallet, Payments and Download History | Assigned member | plan, plan_entitlement, subscription, wallet, wallet_ledger, payment_order, invoice, refund, credit_consumption, profile_download_history |
| Notifications, Preferences and Community | Assigned member | notification_preference, job_alert_preference, notification, notification_delivery, community_post, community_reaction, support_ticket, faq, privacy_preference |
| Analytics | Assigned member | dim_date, dim_candidate, dim_job, fact_application, fact_hiring |
| Integration boundaries | Shared platform responsibility | integration_event, sync_checkpoint, external_reference |
| Talentra AI extension | Shared: Profile + Jobs + platform lead | model_registry, candidate_embedding, job_embedding, match_evaluation, match_evidence, model_run |
| Talentra transparency extension | Shared: Jobs + Admin | reason_code, decision_record, decision_reason, decision_appeal, appeal_review |

## Important design decisions
1. Use a modular monolith initially; split services only when independently scaling or deployment requires it.
2. PostgreSQL is the system of record. AI providers return proposals; backend services validate and persist them.
3. Keep gig requests and assignments separate from ordinary jobs/applications because gig availability, pricing, fulfilment handoff and non-overlap rules differ.
4. Store exact resume version and job version/hash used for every match evaluation.
5. Keep AI recommendations and human decisions separate. Human overrides must not overwrite model output.
6. Enforce recruiter-to-organisation and consultant-to-open-requirement permissions in backend authorization and PostgreSQL row-level security where operationally practical.
7. Candidate blocking must be applied to search, shortlist, profile view, export and download queries.
8. Wallet and payment ledgers, audit events, application status history and download history are append-only. Corrections use compensating records.
9. Money uses NUMERIC and a currency code. Phone numbers use E.164. Timestamps use TIMESTAMPTZ and UTC.
10. The initial vector dimension is a migration contract, not a guess to leave unchecked. Confirm the selected embedding model dimension before production indexing.

## Integration boundaries
| Boundary | Stored | Referenced | Failure/idempotency/audit strategy |
|---|---|---|---|
| Payment gateway | order amount, currency, status, gateway reference | card/bank details stay at provider | retry by idempotency key; webhook inbox/outbox; append status history |
| Identity verification | outcome, provider token, timestamp | raw national ID stays with provider; do not store clear text | pending state on outage; idempotent provider reference; audit access |
| Company verification | outcome, lookup token and encrypted identifier | provider registry details | pending/retry; unique provider reference; audit status changes |
| Gig fulfilment | handoff reference, reconciled status and earnings snapshots | fulfilment execution | retry reconciliation; unique external reference; append snapshots |
| Legacy systems | source IDs, sync cursor, mapped fields | source remains authoritative per-field until cutover | conflict policy per field; idempotent source key; sync audit |
| Messaging | delivery status, provider reference, preferences | message transport | retry with idempotency key; retain minimal template metadata |
| Social sharing | outbound URL and share event | external post content | record event once using idempotency key |
| Maps/geolocation | coordinates and place reference | provider's full place record | optional; preserve user-entered location if unavailable |
| Reviews/salary data | source, value snapshot and refreshed_at | provider's original record | stale marker on outage; attribution and refresh audit |

## Security and lifecycle
- Hash passwords with Argon2id; never store passwords or refresh tokens in clear text.
- Encrypt personal contact and tax identifiers at application/KMS layer; use keyed hashes for exact lookup where needed.
- Do not store payment card/bank details.
- Use role + organisation scope checks; add RLS policies only after tenant context is securely set per transaction.
- Audit sensitive reads, downloads, role changes, decisions, overrides, exports, device revocations and payment actions.
- Soft-delete candidate/profile and organisation records where legal retention permits; support deletion/anonymisation workflows with retention exceptions documented.
- Retain audit and financial ledgers according to applicable legal/accounting requirements; restrict access and avoid unnecessary PII in audit payloads.

## Scope note
The hackathon docket excludes UI and live external-service integration. Talentra may build a UI and AI prototype as product extensions, but the scored foundation remains the logical/physical database, seed generator, query validation, performance evidence, security design, analytics and panel defence.

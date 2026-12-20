# Phase 9: Shared Integration Contracts (Members 2, 3 & 4)

## Overview
Members 2, 3, and 4 MUST consume Member 1's shared authentication, authorization, audit, licensing, and master-data infrastructure instead of implementing parallel auth/RBAC systems.

## FastAPI Dependencies (`backend/app/api/deps.py`)
- `get_current_principal`: Validates Bearer JWT, active `identity.user_session`, account status, device revocation, and optional `org_id` membership. Returns `AuthPrincipal`.
- `get_optional_principal`: Returns `AuthPrincipal | None` for mixed public/authenticated endpoints.
- `require_global_permissions(*codes)`: Strictly checks global roles (`user_role.organisation_id IS NULL`).
- `require_permissions(*codes, org_id_param="org_id")`: Safe-by-default; fails closed with `403` if `org_id_param` is missing/invalid.
- `require_self_or_permission(user_id_param, code)`: Owning user OR global permission holder.

> **Security Warning:** `AuthPrincipal.permissions` merges global + `active_org_id` grants for UI display (`/auth/me`) ONLY. Never inspect `principal.permissions` directly for global authorization decisions.

## Typed Service Contracts (`backend/app/core/contracts.py`)
| Protocol | Default Implementation | Purpose |
| --- | --- | --- |
| `AuditRecorderProtocol` | `app.services.audit_service.record_audit_event` | Atomic redacted audit entries inside caller's transaction |
| `SecurityEventRecorderProtocol` | `app.services.security_event_service.record_security_event` | Categorized security events |
| `UserLookupProtocol` | `DefaultUserLookup` | Active non-deleted user lookup (no credentials) |
| `OrganisationAccessProtocol` | `DefaultOrganisationAccess` | Org membership, org permissions, global permissions |
| `LicenceValidatorProtocol` | `app.services.licensing_service` | Entitlement & device-capacity checks |
| `SubscriptionBoundaryProtocol` | `DefaultSubscriptionBoundary` | Member 4 billing -> licence lifecycle sync |
| `EmailProviderProtocol` | `app.services.email_service.get_email_provider` | Outbound email dispatch adapter |

## Integration Example (Member 3 Router)
```python
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.api.deps import require_permissions
from app.database.session import get_db
from app.schemas.auth import AuthPrincipal
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/organisations/{org_id}/jobs", tags=["Jobs"])

@router.post("")
def create_job(
    org_id: int,
    principal: AuthPrincipal = Depends(require_permissions("jobs:write", org_id_param="org_id")),
    db: Session = Depends(get_db),
):
    record_audit_event(
        db,
        actor_user_id=principal.user_id,
        action_code="jobs.job.created",
        entity_schema="jobs",
        entity_table="job",
        entity_id=123,
    )
    db.commit()
```

## Database Ownership Boundaries
- **Member 1:** `master.*` (12), `identity.*` (11 live + 3 in migration `0002`), `licensing.*` (5).
- **Member 2:** `profile.*`, `ai.*` (embeddings: `vector(768)`).
- **Member 3:** `organisation.*`, `jobs.*`, `transparency.*`.
- **Member 4:** `gig.*`, `sourcing.*`, `billing.*`, `comms.*`, `analytics.*`.

## Error Envelope Format
```json
{
  "error": {
    "code": "insufficient_permissions",
    "message": "Insufficient permissions",
    "details": null,
    "correlation_id": "<uuid-or-null>"
  }
}
```

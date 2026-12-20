"""Reusable security-event recording and querying helper over `identity.audit_event`.

Security events are stored as immutable append-only `identity.audit_event` rows
categorized with canonical action prefixes (`auth.`, `rbac.`, `admin.`, `org.`,
`licensing.`, `security.`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.identity import AuditEvent
from app.services.audit_service import record_audit_event

SECURITY_ACTION_PREFIXES = (
    "auth.",
    "rbac.",
    "security.",
    "licensing.device.",
    "licensing.licence.",
    "admin.user.",
    "admin.session.",
    "org.member.",
    "org.invitation.",
)


def record_security_event(
    db: Session,
    *,
    actor_user_id: int | None,
    event_code: str,
    entity_schema: str = "identity",
    entity_table: str = "user_account",
    entity_id: int | None = None,
    metadata: dict[str, Any] | None = None,
    reason_code: str | None = None,
    ip_address: str | None = None,
    correlation_id: UUID | None = None,
) -> AuditEvent:
    """Append a redacted security event inside the caller's DB transaction."""
    action = event_code if event_code.startswith("security.") else f"security.{event_code}"
    return record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code=action,
        entity_schema=entity_schema,
        entity_table=entity_table,
        entity_id=entity_id,
        after_data=metadata,
        reason_code=reason_code,
        ip_address=ip_address,
        correlation_id=correlation_id,
    )


def list_security_events(
    db: Session,
    *,
    actor_user_id: int | None = None,
    action_prefix: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditEvent], int]:
    """Query immutable audit events belonging to security-relevant categories."""
    stmt = select(AuditEvent)
    if action_prefix is not None:
        safe = action_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(AuditEvent.action_code.like(f"{safe}%", escape="\\"))
    else:
        stmt = stmt.where(
            or_(*(AuditEvent.action_code.like(f"{p}%") for p in SECURITY_ACTION_PREFIXES))
        )

    if actor_user_id is not None:
        stmt = stmt.where(AuditEvent.actor_user_id == actor_user_id)
    if occurred_from is not None:
        stmt = stmt.where(AuditEvent.occurred_at >= occurred_from)
    if occurred_to is not None:
        stmt = stmt.where(AuditEvent.occurred_at <= occurred_to)

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    items = list(
        db.execute(
            stmt.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total

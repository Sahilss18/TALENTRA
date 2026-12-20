"""Reusable append-only audit logging service over `identity.audit_event`.

Designed to be shared by Member 1 and Members 2/3/4 inside the same database
transaction as the business mutation so audited actions commit atomically.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import get_request_context
from app.core.logging import redact_mapping
from app.models.identity import AuditEvent


def _to_json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_json_safe(item) for item in value]
    return str(value)


def _sanitize_audit_payload(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    safe = {str(k): _to_json_safe(v) for k, v in data.items()}
    return redact_mapping(safe)


def snapshot_model(obj: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    """Build a JSON-safe, allowlisted field snapshot of an ORM instance."""
    return {field: _to_json_safe(getattr(obj, field)) for field in fields}


def _parse_correlation_uuid(raw_id: str | None) -> UUID | None:
    if not raw_id:
        return None
    try:
        return UUID(raw_id)
    except ValueError:
        # RequestContext allows arbitrary safe X-Request-ID strings; audit_event expects UUID.
        return None


def record_audit_event(
    db: Session,
    *,
    actor_user_id: int | None,
    action_code: str,
    entity_schema: str,
    entity_table: str,
    entity_id: int | None = None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    reason_code: str | None = None,
    ip_address: str | None = None,
    correlation_id: UUID | None = None,
    occurred_at: datetime | None = None,
) -> AuditEvent:
    """Append an audit event inside the caller's active database transaction."""
    ctx = get_request_context()
    resolved_ip = ip_address if ip_address is not None else (ctx.ip_address if ctx else None)
    resolved_corr = (
        correlation_id
        if correlation_id is not None
        else _parse_correlation_uuid(ctx.correlation_id if ctx else None)
    )

    event_kwargs: dict[str, Any] = {
        "actor_user_id": actor_user_id,
        "action_code": action_code[:100],
        "entity_schema": entity_schema[:63],
        "entity_table": entity_table[:63],
        "entity_id": entity_id,
        "ip_address": resolved_ip,
        "correlation_id": resolved_corr,
        "before_data": _sanitize_audit_payload(before_data),
        "after_data": _sanitize_audit_payload(after_data),
        "reason_code": reason_code[:80] if reason_code else None,
        "created_by": actor_user_id,
    }
    if occurred_at is not None:
        event_kwargs["occurred_at"] = occurred_at
    event = AuditEvent(**event_kwargs)
    db.add(event)
    return event


def list_audit_events(
    db: Session,
    *,
    actor_user_id: int | None = None,
    action_code: str | None = None,
    entity_schema: str | None = None,
    entity_table: str | None = None,
    entity_id: int | None = None,
    correlation_id: UUID | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditEvent], int]:
    """Read-only paginated query over `identity.audit_event`."""
    stmt = select(AuditEvent)
    count_stmt = select(func.count()).select_from(AuditEvent)

    filters = []
    if actor_user_id is not None:
        filters.append(AuditEvent.actor_user_id == actor_user_id)
    if action_code is not None:
        filters.append(AuditEvent.action_code == action_code)
    if entity_schema is not None:
        filters.append(AuditEvent.entity_schema == entity_schema)
    if entity_table is not None:
        filters.append(AuditEvent.entity_table == entity_table)
    if entity_id is not None:
        filters.append(AuditEvent.entity_id == entity_id)
    if correlation_id is not None:
        filters.append(AuditEvent.correlation_id == correlation_id)
    if occurred_from is not None:
        filters.append(AuditEvent.occurred_at >= occurred_from)
    if occurred_to is not None:
        filters.append(AuditEvent.occurred_at <= occurred_to)

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.execute(count_stmt).scalar_one())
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

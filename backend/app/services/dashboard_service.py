"""Real-time SQL aggregate metrics for the administrative dashboard."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models.identity import AuditEvent, UserAccount, UserRole, UserSession
from app.models.licensing import Licence, LoginAttempt, RegisteredDevice, SeatAllocation
from app.services.security_event_service import list_security_events


def get_admin_dashboard_summary(db: Session, *, recent_limit: int = 10) -> dict[str, Any]:
    """Compute live administrative totals directly from PostgreSQL/SQLite.

    Never fabricates or hardcodes metrics. `organisations_with_members` reflects
    distinct non-null `identity.user_role.organisation_id` values owned by Member 1
    (Member 3 owns the full `organisation.organisation` catalogue).
    """
    now = datetime.now(UTC)

    status_rows = db.execute(
        select(UserAccount.account_status, func.count(UserAccount.id))
        .where(UserAccount.deleted_at.is_(None))
        .group_by(UserAccount.account_status)
    ).all()
    users_by_status = {str(status): int(cnt) for status, cnt in status_rows}
    soft_deleted_users = int(
        db.execute(
            select(func.count(UserAccount.id)).where(UserAccount.deleted_at.is_not(None))
        ).scalar_one()
    )
    total_users = sum(users_by_status.values()) + soft_deleted_users

    organisations_with_members = int(
        db.execute(
            select(func.count(distinct(UserRole.organisation_id))).where(
                UserRole.organisation_id.is_not(None)
            )
        ).scalar_one()
    )
    org_membership_assignments = int(
        db.execute(
            select(func.count(UserRole.id)).where(UserRole.organisation_id.is_not(None))
        ).scalar_one()
    )

    total_sessions = int(db.execute(select(func.count(UserSession.id))).scalar_one())
    active_sessions = int(
        db.execute(
            select(func.count(UserSession.id)).where(
                UserSession.ended_at.is_(None),
                UserSession.expires_at > now,
            )
        ).scalar_one()
    )

    total_devices = int(db.execute(select(func.count(RegisteredDevice.id))).scalar_one())
    revoked_devices = int(
        db.execute(
            select(func.count(RegisteredDevice.id)).where(RegisteredDevice.revoked_at.is_not(None))
        ).scalar_one()
    )

    licence_rows = db.execute(
        select(Licence.status, func.count(Licence.id)).group_by(Licence.status)
    ).all()
    licences_by_status = {str(status): int(cnt) for status, cnt in licence_rows}
    active_seats = int(
        db.execute(
            select(func.count(SeatAllocation.id)).where(SeatAllocation.released_at.is_(None))
        ).scalar_one()
    )

    failed_logins_total = int(
        db.execute(
            select(func.count(LoginAttempt.id)).where(LoginAttempt.success.is_(False))
        ).scalar_one()
    )

    recent_security, _ = list_security_events(db, limit=recent_limit, offset=0)
    recent_admin = list(
        db.execute(
            select(AuditEvent)
            .where(
                AuditEvent.action_code.like("admin.%")
                | AuditEvent.action_code.like("master.%")
                | AuditEvent.action_code.like("rbac.%")
                | AuditEvent.action_code.like("licensing.%")
                | AuditEvent.action_code.like("org.%")
                | AuditEvent.action_code.like("bootstrap.%")
            )
            .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(recent_limit)
        )
        .scalars()
        .all()
    )

    return {
        "generated_at": now,
        "users": {
            "total": total_users,
            "active": users_by_status.get("active", 0),
            "pending": users_by_status.get("pending", 0),
            "suspended": users_by_status.get("suspended", 0),
            "closed": users_by_status.get("closed", 0),
            "soft_deleted": soft_deleted_users,
        },
        "organisations": {
            "organisations_with_members": organisations_with_members,
            "membership_role_assignments": org_membership_assignments,
        },
        "sessions": {
            "total": total_sessions,
            "active": active_sessions,
        },
        "devices": {
            "total": total_devices,
            "active": total_devices - revoked_devices,
            "revoked": revoked_devices,
        },
        "licences": {
            "total": sum(licences_by_status.values()),
            "by_status": licences_by_status,
            "active_seats": active_seats,
        },
        "security": {
            "failed_logins_total": failed_logins_total,
        },
        "recent_security_events": recent_security,
        "recent_admin_actions": recent_admin,
    }

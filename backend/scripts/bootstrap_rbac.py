"""Explicit, operator-invoked RBAC bootstrap CLI (never runs automatically on startup).

Examples (from backend/ directory after configuring local backend/.env):
    python scripts/bootstrap_rbac.py sync --dry-run
    python scripts/bootstrap_rbac.py sync --apply
    python scripts/bootstrap_rbac.py grant-platform-admin \\
        --email admin@example.com --role super_admin --apply

Safety guarantees:
- Defaults to --dry-run (rolls back transaction).
- Never deletes custom roles or unknown permissions.
- Never prints database URLs, passwords, or secrets.
- In staging/production, requires BOOTSTRAP_CONFIRM_ENV matching APP_ENV.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from sqlalchemy import select

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.database.session import get_db_manager  # noqa: E402
from app.models.identity import Role, UserAccount, UserRole  # noqa: E402
from app.services.audit_service import record_audit_event  # noqa: E402
from app.services.rbac_admin_service import bootstrap_rbac  # noqa: E402
from app.services.rbac_service import acquire_global_admin_lock  # noqa: E402


def _confirm_env_if_protected(app_env: str, apply: bool) -> None:
    if apply and app_env in {"staging", "production"}:
        confirmed = os.getenv("BOOTSTRAP_CONFIRM_ENV", "").strip()
        if confirmed != app_env:
            raise SystemExit(
                f"Refusing to apply bootstrap in '{app_env}' without "
                f"BOOTSTRAP_CONFIRM_ENV={app_env}."
            )


def _cmd_sync(apply: bool) -> int:
    settings = get_settings()
    _confirm_env_if_protected(settings.app_env, apply)
    manager = get_db_manager()
    with manager.create_session() as db:
        summary = bootstrap_rbac(db, dry_run=not apply)
    manager.dispose()
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def _cmd_grant_admin(email: str, role_code: str, *, apply: bool, activate_pending: bool) -> int:
    settings = get_settings()
    _confirm_env_if_protected(settings.app_env, apply)
    normalized_email = email.strip().lower()
    manager = get_db_manager()
    with manager.create_session() as db:
        acquire_global_admin_lock(db)
        user = db.execute(
            select(UserAccount).where(UserAccount.email == normalized_email)
        ).scalar_one_or_none()
        if user is None or user.deleted_at is not None:
            raise SystemExit("Target user account does not exist or is soft-deleted.")

        role = db.execute(select(Role).where(Role.code == role_code)).scalar_one_or_none()
        if role is None or not role.is_system_role:
            raise SystemExit(f"System role '{role_code}' not found. Run 'sync --apply' first.")
        if role_code not in {"super_admin", "platform_admin"}:
            raise SystemExit(
                f"Role '{role_code}' is not a platform-admin role "
                "(allowed: super_admin, platform_admin)."
            )

        status_before = user.account_status
        if user.account_status == "pending" and activate_pending:
            user.account_status = "active"
        elif user.account_status != "active":
            raise SystemExit(
                f"User account_status is '{user.account_status}'. Pass --activate-pending "
                "only for pending accounts."
            )

        existing = db.execute(
            select(UserRole).where(
                UserRole.user_account_id == user.id,
                UserRole.role_id == role.id,
                UserRole.organisation_id.is_(None),
            )
        ).scalar_one_or_none()
        if existing is not None:
            print(json.dumps({"status": "already_granted", "user_id": user.id, "role": role.code}))
            db.rollback()
            manager.dispose()
            return 0

        ur = UserRole(user_account_id=user.id, role_id=role.id, organisation_id=None)
        db.add(ur)
        db.flush()
        record_audit_event(
            db,
            actor_user_id=None,
            action_code="bootstrap.platform_admin.granted",
            entity_schema="identity",
            entity_table="user_role",
            entity_id=ur.id,
            before_data={"account_status": status_before},
            after_data={
                "user_account_id": user.id,
                "account_status": user.account_status,
                "role_code": role.code,
                "scope": "global",
            },
            reason_code="initial_bootstrap",
        )
        if apply:
            db.commit()
        else:
            db.rollback()
        result = {
            "dry_run": not apply,
            "status": "granted",
            "user_id": user.id,
            "role": role.code,
        }
    manager.dispose()
    print(json.dumps(result, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Talentra RBAC bootstrap utility")
    sub = parser.add_subparsers(dest="command", required=True)

    sync_p = sub.add_parser("sync", help="Idempotently create canonical roles & permissions")
    sync_p.add_argument("--apply", action="store_true", help="Commit changes (default: dry-run)")
    sync_p.add_argument("--dry-run", action="store_true", help="Preview changes without committing")

    grant_p = sub.add_parser(
        "grant-platform-admin",
        help="Grant an existing user a global canonical system role",
    )
    grant_p.add_argument("--email", required=True)
    grant_p.add_argument("--role", default="super_admin")
    grant_p.add_argument("--activate-pending", action="store_true")
    grant_p.add_argument("--apply", action="store_true")

    args = parser.parse_args()
    if args.command == "sync":
        return _cmd_sync(apply=bool(args.apply and not args.dry_run))
    return _cmd_grant_admin(
        args.email,
        args.role,
        apply=bool(args.apply),
        activate_pending=bool(args.activate_pending),
    )


if __name__ == "__main__":
    raise SystemExit(main())

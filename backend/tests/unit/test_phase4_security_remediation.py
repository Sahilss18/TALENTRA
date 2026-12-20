"""Mandatory Phase 4 security remediation regression tests (no Neon required)."""

from __future__ import annotations

from collections.abc import Generator
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from tests.unit.test_auth_phase3 import _build_sqlite_test_meta

from app.api.deps import require_permissions
from app.core.config import Settings, get_settings
from app.core.logging import REDACTED, redact_mapping
from app.core.passwords import hash_password
from app.core.permissions import (
    PERM_AUDIT_READ,
    PERM_MASTER_WRITE,
    PERM_SESSION_READ,
    PERM_SESSION_REVOKE,
    PERM_USER_MANAGE,
    PERM_USER_READ,
)
from app.database.mixins import install_immutability_guard
from app.database.session import DatabaseManager, get_db
from app.main import create_app
from app.models import (
    AuditEvent,
    Credential,
    Permission,
    Role,
    RolePermission,
    UserAccount,
    UserRole,
)
from app.schemas.auth import AuthPrincipal
from app.services.audit_service import record_audit_event
from app.services.rbac_service import get_active_global_permission_holder_ids

TEST_JWT_SECRET = "r" * 64


@pytest.fixture()
def sec_env():
    install_immutability_guard(Session)
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={
            "schema_translate_map": {
                "master": None,
                "identity": None,
                "licensing": None,
                "organisation": None,
                "profile": None,
                "billing": None,
            }
        },
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fks(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    _build_sqlite_test_meta().create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        class_=Session,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    cfg = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        jwt_secret=TEST_JWT_SECRET,
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
    )
    app = create_app(settings=cfg, db_manager=DatabaseManager(cfg))

    # Test routes verifying legitimate org-scoped RBAC and fail-closed missing org param.
    @app.get("/_test/org/{org_id}/resource")
    def _org_resource(
        org_id: int,
        principal: Annotated[
            AuthPrincipal,
            Depends(require_permissions(PERM_USER_READ, org_id_param="org_id")),
        ],
    ):
        return {"org_id": org_id, "user_id": principal.user_id}

    @app.get("/_test/org-missing-param")
    def _org_missing_param(
        _principal: Annotated[
            AuthPrincipal,
            Depends(require_permissions(PERM_USER_READ, org_id_param="org_id")),
        ],
    ):
        return {"ok": True}

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: cfg

    with session_factory() as db:
        global_admin = UserAccount(
            email="global@example.com",
            display_name="Global Admin",
            account_status="active",
        )
        second_admin = UserAccount(
            email="global2@example.com",
            display_name="Second Global Admin",
            account_status="active",
        )
        org_admin = UserAccount(
            email="org55@example.com",
            display_name="Org 55 Admin",
            account_status="active",
        )
        target_user = UserAccount(
            email="target@example.com",
            display_name="Target User",
            account_status="pending",
        )
        db.add_all([global_admin, second_admin, org_admin, target_user])
        db.flush()
        for u in (global_admin, second_admin, org_admin, target_user):
            db.add(
                Credential(
                    user_account_id=u.id,
                    credential_type="password",
                    password_hash=hash_password("ValidPass!2026"),
                    created_by=u.id,
                )
            )

        all_perms = [
            Permission(code=PERM_MASTER_WRITE),
            Permission(code=PERM_AUDIT_READ),
            Permission(code=PERM_USER_READ),
            Permission(code=PERM_USER_MANAGE),
            Permission(code=PERM_SESSION_READ),
            Permission(code=PERM_SESSION_REVOKE),
        ]
        role = Role(code="all_perms_role", name="All Perms Role")
        db.add(role)
        db.add_all(all_perms)
        db.flush()
        for p in all_perms:
            db.add(RolePermission(role_id=role.id, permission_id=p.id))

        # Global admins have organisation_id=None; org_admin has organisation_id=55 ONLY.
        db.add_all(
            [
                UserRole(user_account_id=global_admin.id, role_id=role.id, organisation_id=None),
                UserRole(user_account_id=second_admin.id, role_id=role.id, organisation_id=None),
                UserRole(user_account_id=org_admin.id, role_id=role.id, organisation_id=55),
            ]
        )
        db.commit()
        ids = {
            "global": global_admin.id,
            "global2": second_admin.id,
            "org55": org_admin.id,
            "target": target_user.id,
        }

    with TestClient(app, raise_server_exceptions=False) as client:
        g1_login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "global@example.com",
                "password": "ValidPass!2026",
                "device_identifier": "g1-dev",
            },
        ).json()
        g2_login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "global2@example.com",
                "password": "ValidPass!2026",
                "device_identifier": "g2-dev",
            },
        ).json()
        org_login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "org55@example.com",
                "password": "ValidPass!2026",
                "device_identifier": "org55-dev",
                "organisation_id": 55,
            },
        ).json()
        yield client, session_factory, ids, g1_login, g2_login, org_login

    engine.dispose()


def _hdr(login_resp: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {login_resp['access_token']}"}


def test_org_scoped_role_cannot_escalate_to_global_admin_or_cross_user_sessions(sec_env):
    client, _, ids, g1_login, _, org_login = sec_env
    org_hdr = _hdr(org_login)
    g1_hdr = _hdr(g1_login)

    # Every global admin route rejects the org-55-scoped token AND leaks no permission codes.
    blocked_calls = [
        client.post(
            "/api/v1/admin/master-data/countries",
            json={"iso2": "US", "name": "United States"},
            headers=org_hdr,
        ),
        client.get("/api/v1/admin/audit-events", headers=org_hdr),
        client.get("/api/v1/admin/users", headers=org_hdr),
        client.patch(
            f"/api/v1/admin/users/{ids['global']}/status",
            json={"account_status": "suspended"},
            headers=org_hdr,
        ),
        client.delete(f"/api/v1/admin/users/{ids['global']}", headers=org_hdr),
        client.get(f"/api/v1/sessions/users/{ids['global']}", headers=org_hdr),
        client.get("/api/v1/master-data/countries?is_active=false", headers=org_hdr),
    ]
    for resp in blocked_calls:
        assert resp.status_code == 403
        err = resp.json()["error"]
        assert err["details"] is None
        assert "master:write" not in resp.text
        assert "user:manage" not in resp.text
        assert "audit:read" not in resp.text
        assert "session:revoke" not in resp.text

    # Cross-user session revoke by org-only role returns same 404 as missing session.
    revoke_other = client.post(
        f"/api/v1/sessions/{g1_login['session_id']}/revoke",
        json={"reason_code": "escalate"},
        headers=org_hdr,
    )
    revoke_missing = client.post(
        "/api/v1/sessions/999999/revoke",
        json={"reason_code": "probe"},
        headers=org_hdr,
    )
    assert revoke_other.status_code == 404
    assert revoke_missing.status_code == 404
    assert revoke_other.json()["error"]["code"] == revoke_missing.json()["error"]["code"]
    assert revoke_other.json()["error"]["message"] == revoke_missing.json()["error"]["message"]

    # Legitimate org-scoped RBAC still works for org 55 and denies org 99.
    assert client.get("/_test/org/55/resource", headers=org_hdr).status_code == 200
    assert client.get("/_test/org/99/resource", headers=org_hdr).status_code == 403
    # Misconfigured/missing org_id_param fails closed (403).
    assert client.get("/_test/org-missing-param", headers=org_hdr).status_code == 403

    # Same permissions granted globally succeed on all global endpoints.
    assert (
        client.post(
            "/api/v1/admin/master-data/countries",
            json={"iso2": "US", "name": "United States"},
            headers=g1_hdr,
        ).status_code
        == 201
    )
    assert client.get("/api/v1/admin/audit-events", headers=g1_hdr).status_code == 200
    assert client.get("/api/v1/admin/users", headers=g1_hdr).status_code == 200
    assert client.get(f"/api/v1/sessions/users/{ids['org55']}", headers=g1_hdr).status_code == 200
    assert (
        client.get("/api/v1/master-data/countries?is_active=false", headers=g1_hdr).status_code
        == 200
    )


def test_self_lockout_and_last_global_admin_protection(sec_env):
    client, _, ids, g1_login, g2_login, _ = sec_env
    g1_hdr = _hdr(g1_login)
    g2_hdr = _hdr(g2_login)

    # Global admin cannot suspend or soft-delete themselves.
    self_suspend = client.patch(
        f"/api/v1/admin/users/{ids['global']}/status",
        json={"account_status": "suspended"},
        headers=g1_hdr,
    )
    assert self_suspend.status_code == 409
    assert self_suspend.json()["error"]["code"] == "self_action_forbidden"

    self_delete = client.delete(f"/api/v1/admin/users/{ids['global']}", headers=g1_hdr)
    assert self_delete.status_code == 409
    assert self_delete.json()["error"]["code"] == "self_action_forbidden"

    # Admin 1 CAN suspend Admin 2 (since Admin 1 remains active).
    r_suspend_g2 = client.patch(
        f"/api/v1/admin/users/{ids['global2']}/status",
        json={"account_status": "suspended"},
        headers=g1_hdr,
    )
    assert r_suspend_g2.status_code == 200

    # Admin 2's token is now revoked (401).
    assert client.get("/api/v1/auth/me", headers=g2_hdr).status_code == 401

    # Verify PostgreSQL row-lock clause is emitted for last-admin check.
    class _FakePGDialect:
        name = "postgresql"

    class _FakeResult:
        def scalars(self):
            return self

        def all(self):
            return [ids["global"]]

    class _FakePGSession:
        def __init__(self):
            self.queries: list[str] = []

        def get_bind(self):
            return type("_Bind", (), {"dialect": _FakePGDialect()})()

        def execute(self, stmt, _params=None):
            self.queries.append(str(stmt.compile(dialect=postgresql.dialect())))
            return _FakeResult()

    fake_pg = _FakePGSession()
    holders = get_active_global_permission_holder_ids(
        fake_pg,  # type: ignore[arg-type]
        PERM_USER_MANAGE,
        for_update=True,
    )
    assert "pg_advisory_xact_lock" in fake_pg.queries[0]
    assert "FOR UPDATE" in fake_pg.queries[1]
    assert holders == [ids["global"]]


def test_last_global_admin_service_guard_when_only_one_remains(sec_env):
    _, session_factory, ids, _, _, _ = sec_env
    from app.core.exceptions import ConflictError
    from app.services.admin_service import soft_delete_user, update_user_status

    with session_factory() as db:
        # First suspend global2 so only global remains active.
        update_user_status(
            db,
            ids["global2"],
            account_status="suspended",
            actor_user_id=ids["global"],
        )
        # Even a distinct actor cannot suspend or soft-delete the last active global admin.
        with pytest.raises(ConflictError) as exc1:
            update_user_status(
                db,
                ids["global"],
                account_status="suspended",
                actor_user_id=ids["target"],
            )
        assert exc1.value.code == "last_admin_protected"

        with pytest.raises(ConflictError) as exc2:
            soft_delete_user(db, ids["global"], actor_user_id=ids["target"])
        assert exc2.value.code == "last_admin_protected"


def test_account_status_transitions_and_audit_pii_minimization(sec_env):
    client, session_factory, ids, g1_login, _, _ = sec_env
    g1_hdr = _hdr(g1_login)
    tid = ids["target"]

    # No-op pending -> pending does not create an audit event.
    assert (
        client.patch(
            f"/api/v1/admin/users/{tid}/status",
            json={"account_status": "pending"},
            headers=g1_hdr,
        ).status_code
        == 200
    )
    with session_factory() as db:
        assert (
            db.execute(
                select(AuditEvent).where(AuditEvent.action_code == "admin.user.status_updated")
            ).all()
            == []
        )

    # Valid transition pending -> active -> closed.
    assert (
        client.patch(
            f"/api/v1/admin/users/{tid}/status",
            json={"account_status": "active"},
            headers=g1_hdr,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/admin/users/{tid}/status",
            json={"account_status": "closed"},
            headers=g1_hdr,
        ).status_code
        == 200
    )

    # Closed -> active is rejected (409).
    reopen = client.patch(
        f"/api/v1/admin/users/{tid}/status",
        json={"account_status": "active"},
        headers=g1_hdr,
    )
    assert reopen.status_code == 409
    assert reopen.json()["error"]["code"] == "invalid_status_transition"

    # Soft-delete target, then verify reactivating is rejected (409 account_deleted).
    assert client.delete(f"/api/v1/admin/users/{tid}", headers=g1_hdr).status_code == 200
    reactivate = client.patch(
        f"/api/v1/admin/users/{tid}/status",
        json={"account_status": "active"},
        headers=g1_hdr,
    )
    assert reactivate.status_code == 409
    assert reactivate.json()["error"]["code"] == "account_deleted"

    # Audit snapshots omit email/display_name PII.
    with session_factory() as db:
        events = (
            db.execute(
                select(AuditEvent).where(AuditEvent.entity_table == "user_account")
            )
            .scalars()
            .all()
        )
        assert len(events) == 3
        for ev in events:
            for snap in (ev.before_data, ev.after_data):
                if snap is not None:
                    assert "email" not in snap
                    assert "display_name" not in snap
                    assert "phone_e164" not in snap


def test_compound_sensitive_audit_keys_redacted(sec_env):
    _, session_factory, ids, _, _, _ = sec_env
    payload = {
        "new_password": "pw1",
        "old_password": "pw2",
        "bearer_token": "tok1",
        "client_secret": "sec1",
        "webhook_secret": "sec2",
        "service_api_key": "k1",
        "token_count": 42,
        "display_name": "Safe Name",
        "nested": [{"auth_token": "tok2", "db_dsn": "dsn://secret"}],
    }
    redacted = redact_mapping(payload)
    for k in (
        "new_password",
        "old_password",
        "bearer_token",
        "client_secret",
        "webhook_secret",
        "service_api_key",
    ):
        assert redacted[k] == REDACTED
    assert redacted["token_count"] == 42
    assert redacted["display_name"] == "Safe Name"
    assert redacted["nested"][0]["auth_token"] == REDACTED
    assert redacted["nested"][0]["db_dsn"] == REDACTED

    with session_factory() as db:
        ev = record_audit_event(
            db,
            actor_user_id=ids["global"],
            action_code="test.compound_redaction",
            entity_schema="identity",
            entity_table="user_account",
            entity_id=ids["target"],
            after_data=payload,
        )
        db.commit()
        assert ev.after_data is not None
        assert ev.after_data["new_password"] == REDACTED
        assert ev.after_data["bearer_token"] == REDACTED
        assert ev.after_data["client_secret"] == REDACTED


def test_noop_patch_skips_audit_and_inactive_parent_rejected(sec_env):
    client, session_factory, _, g1_login, _, _ = sec_env
    g1_hdr = _hdr(g1_login)

    country = client.post(
        "/api/v1/admin/master-data/countries",
        json={"iso2": "IN", "name": "India"},
        headers=g1_hdr,
    ).json()

    # Empty PATCH and identical-value PATCH create zero audit events.
    assert (
        client.patch(
            f"/api/v1/admin/master-data/countries/{country['id']}",
            json={},
            headers=g1_hdr,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/admin/master-data/countries/{country['id']}",
            json={"name": "India"},
            headers=g1_hdr,
        ).status_code
        == 200
    )
    with session_factory() as db:
        events = (
            db.execute(
                select(AuditEvent).where(AuditEvent.entity_table == "country")
            )
            .scalars()
            .all()
        )
        assert [e.action_code for e in events] == ["master.country.created"]

    # Deactivate country -> creating active state under it fails (400 inactive_parent).
    assert (
        client.delete(
            f"/api/v1/admin/master-data/countries/{country['id']}",
            headers=g1_hdr,
        ).status_code
        == 200
    )
    bad_state = client.post(
        "/api/v1/admin/master-data/states",
        json={"country_id": country["id"], "name": "Karnataka", "is_active": True},
        headers=g1_hdr,
    )
    assert bad_state.status_code == 400
    assert bad_state.json()["error"]["code"] == "inactive_parent"

    # Historical direct lookup by ID still succeeds publicly.
    hist = client.get(f"/api/v1/master-data/countries/{country['id']}")
    assert hist.status_code == 200
    assert hist.json()["is_active"] is False

    # Public inactive list is blocked (401).
    assert client.get("/api/v1/master-data/countries?is_active=false").status_code == 401

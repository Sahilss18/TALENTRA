"""Tests for Phases D, E & F: dashboard, security events, devices, licensing & lookups."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from tests.unit.test_auth_phase3 import _build_sqlite_test_meta

from app.core.config import Settings, get_settings
from app.core.contracts import DefaultSubscriptionBoundary
from app.core.passwords import hash_password
from app.database.mixins import install_immutability_guard
from app.database.session import DatabaseManager, get_db
from app.main import create_app
from app.models import Credential, RegisteredDevice, Role, UserAccount, UserRole
from app.services.rbac_admin_service import bootstrap_rbac

TEST_JWT_SECRET = "d" * 64


@pytest.fixture()
def admin_lic_env():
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
    def _fk(conn, _rec) -> None:
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    _build_sqlite_test_meta().create_all(engine)
    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    cfg = Settings(_env_file=None, app_env="test", jwt_secret=TEST_JWT_SECRET)
    app = create_app(settings=cfg, db_manager=DatabaseManager(cfg))

    def _override_db() -> Generator[Session, None, None]:
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: cfg

    with TestClient(app) as client:
        yield client, sf

    engine.dispose()


def _user(db: Session, email: str) -> UserAccount:
    u = UserAccount(email=email, display_name=email.split("@")[0], account_status="active")
    db.add(u)
    db.flush()
    db.add(
        Credential(
            user_account_id=u.id,
            credential_type="password",
            password_hash=hash_password("StrongPass!123"),
        )
    )
    db.commit()
    return u


def _login(client: TestClient, email: str, device: str = "dev-1") -> tuple[dict[str, str], dict]:
    r = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPass!123", "device_identifier": device},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


def test_licensing_crud_seats_validation_and_subscription_boundary(admin_lic_env):
    client, sf = admin_lic_env
    with sf() as db:
        bootstrap_rbac(db, dry_run=False)
        admin = _user(db, "admin@example.com")
        u1 = _user(db, "u1@example.com")
        u2 = _user(db, "u2@example.com")
        sr = db.execute(select(Role).where(Role.code == "super_admin")).scalar_one()
        db.add(UserRole(user_account_id=admin.id, role_id=sr.id, organisation_id=None))
        db.commit()
        u1_id, u2_id, admin_id = u1.id, u2.id, admin.id

    h_admin, _ = _login(client, "admin@example.com", "adm-dev")

    # Create licence with 1 seat and 1 device per user.
    lic = client.post(
        "/api/v1/admin/licences",
        json={
            "subscription_id": 500,
            "max_users": 1,
            "max_devices_per_user": 1,
            "status": "active",
        },
        headers=h_admin,
    )
    assert lic.status_code == 201, lic.text
    lic_id = lic.json()["id"]

    # Allocate seat to u1 succeeds; second user blocked by max_users=1.
    s1 = client.post(
        f"/api/v1/admin/licences/{lic_id}/seats",
        json={"user_account_id": u1_id},
        headers=h_admin,
    )
    assert s1.status_code == 201
    s2_fail = client.post(
        f"/api/v1/admin/licences/{lic_id}/seats",
        json={"user_account_id": u2_id},
        headers=h_admin,
    )
    assert s2_fail.status_code == 409

    # u1 logs in on devA, blocked on devB (max_devices_per_user=1).
    h_u1, _ = _login(client, "u1@example.com", "devA")
    dev_b = client.post(
        "/api/v1/auth/login",
        json={
            "email": "u1@example.com",
            "password": "StrongPass!123",
            "device_identifier": "devB",
        },
    )
    assert dev_b.status_code == 403

    # Usage & validation endpoints reflect real DB counts.
    usage = client.get(f"/api/v1/admin/licences/{lic_id}/usage", headers=h_admin)
    assert usage.status_code == 200
    assert usage.json()["active_seats"] == 1
    assert usage.json()["remaining_seats"] == 0
    assert usage.json()["active_sessions"] == 1

    val = client.get(f"/api/v1/admin/licences/validate/user/{u1_id}", headers=h_admin)
    assert val.status_code == 200
    assert val.json()["valid"] is True
    assert val.json()["remaining_devices"] == 0

    # Self-service device revoke ends session and prevents enumeration across users.
    devs = client.get("/api/v1/devices", headers=h_u1)
    assert devs.status_code == 200
    dev_id = devs.json()["items"][0]["id"]

    h_u2, _ = _login(client, "u2@example.com", "u2-dev")
    assert client.post(f"/api/v1/devices/{dev_id}/revoke", json={}, headers=h_u2).status_code == 404

    rev = client.post(
        f"/api/v1/devices/{dev_id}/revoke",
        json={"reason_code": "lost_laptop"},
        headers=h_u1,
    )
    assert rev.status_code == 200
    assert rev.json()["sessions_revoked"] == 1
    assert client.get("/api/v1/auth/me", headers=h_u1).status_code == 401

    # Release seat allows u2 to receive seat.
    assert (
        client.post(
            f"/api/v1/admin/licences/{lic_id}/seats/release",
            json={"user_account_id": u1_id},
            headers=h_admin,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/admin/licences/{lic_id}/seats",
            json={"user_account_id": u2_id},
            headers=h_admin,
        ).status_code
        == 201
    )

    # Invalid terminal transition check via SubscriptionBoundaryProtocol.
    with sf() as db:
        boundary = DefaultSubscriptionBoundary()
        changed = boundary.on_subscription_status_changed(
            db,
            subscription_id=500,
            new_licence_status="revoked",
            actor_user_id=admin_id,
            reason_code="billing_cancelled",
        )
        assert changed == 1
    assert (
        client.patch(
            f"/api/v1/admin/licences/{lic_id}/status",
            json={"status": "active"},
            headers=h_admin,
        ).status_code
        == 409
    )


def test_dashboard_security_events_sessions_devices_and_lookup_get(admin_lic_env):
    client, sf = admin_lic_env
    with sf() as db:
        bootstrap_rbac(db, dry_run=False)
        admin = _user(db, "dash@example.com")
        u = _user(db, "target@example.com")
        sr = db.execute(select(Role).where(Role.code == "super_admin")).scalar_one()
        db.add(UserRole(user_account_id=admin.id, role_id=sr.id, organisation_id=None))
        db.add(UserRole(user_account_id=u.id, role_id=sr.id, organisation_id=99))
        db.commit()
        u_id = u.id

    h_admin, _ = _login(client, "dash@example.com", "adm")
    # Failed login generates a login_attempt record.
    client.post(
        "/api/v1/auth/login",
        json={
            "email": "target@example.com",
            "password": "BadPassword!123",
            "device_identifier": "bad",
        },
    )
    _login(client, "target@example.com", "ok-dev")

    dash = client.get("/api/v1/admin/dashboard", headers=h_admin)
    assert dash.status_code == 200, dash.text
    d = dash.json()
    assert d["users"]["total"] == 2
    assert d["users"]["active"] == 2
    assert d["sessions"]["active"] == 2
    assert d["security"]["failed_logins_total"] == 1
    assert d["organisations"]["organisations_with_members"] == 1

    # Admin lists sessions, devices, login attempts, security events.
    assert client.get("/api/v1/admin/sessions", headers=h_admin).json()["meta"]["total"] == 2
    assert client.get("/api/v1/admin/devices", headers=h_admin).json()["meta"]["total"] == 2
    failed_attempts = client.get(
        "/api/v1/admin/login-attempts?success=false",
        headers=h_admin,
    )
    assert failed_attempts.json()["meta"]["total"] == 1
    assert client.get("/api/v1/admin/security-events", headers=h_admin).status_code == 200

    # Admin revokes target user's device.
    with sf() as db:
        tdev = db.execute(
            select(RegisteredDevice).where(RegisteredDevice.user_account_id == u_id)
        ).scalar_one()
        tdev_id = tdev.id
    r = client.post(
        f"/api/v1/admin/devices/{tdev_id}/revoke",
        json={"reason_code": "compromised"},
        headers=h_admin,
    )
    assert r.status_code == 200
    assert r.json()["sessions_revoked"] == 1

    # Master-data single-record lookup parity routes exist and return 404 for unknown IDs.
    assert client.get("/api/v1/master-data/lookup-types/99999").status_code == 404
    assert client.get("/api/v1/master-data/lookup-values/99999").status_code == 404


def test_admin_sessions_active_only_excludes_expired_and_family_revocation(admin_lic_env):
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from sqlalchemy import text

    from app.models import UserSession
    from app.services.session_service import (
        assign_token_family_id,
        has_token_family_column,
        revoke_session_family,
    )

    client, sf = admin_lic_env
    with sf() as db:
        bootstrap_rbac(db, dry_run=False)
        admin = _user(db, "fam_admin@example.com")
        sr = db.execute(select(Role).where(Role.code == "super_admin")).scalar_one()
        db.add(UserRole(user_account_id=admin.id, role_id=sr.id, organisation_id=None))
        db.commit()
        admin_id = admin.id

    h_admin, _ = _login(client, "fam_admin@example.com", "adm-dev")

    # Insert an already-expired session with ended_at=NULL.
    with sf() as db:
        past = datetime.now(UTC) - timedelta(hours=2)
        db.add(
            UserSession(
                user_account_id=admin_id,
                device_identifier="expired-dev",
                refresh_token_hash="expired_hash_value_1",
                started_at=past - timedelta(hours=1),
                last_activity_at=past - timedelta(hours=1),
                expires_at=past,
            )
        )
        db.commit()

    active_resp = client.get("/api/v1/admin/sessions?active_only=true", headers=h_admin)
    assert active_resp.status_code == 200
    assert active_resp.json()["meta"]["total"] == 1
    all_resp = client.get("/api/v1/admin/sessions?active_only=false", headers=h_admin)
    assert all_resp.json()["meta"]["total"] == 2

    # Simulate migration 0002 adding token_family_id and verify family revocation helper.
    with sf() as db:
        assert has_token_family_column(db) is False
        db.execute(text("ALTER TABLE user_session ADD COLUMN token_family_id TEXT"))
        db.commit()
        assert has_token_family_column(db) is True

        now = datetime.now(UTC)
        s1 = UserSession(
            user_account_id=admin_id,
            device_identifier="fam-d1",
            refresh_token_hash="fam_hash_1",
            started_at=now,
            last_activity_at=now,
            expires_at=now + timedelta(days=1),
        )
        s2 = UserSession(
            user_account_id=admin_id,
            device_identifier="fam-d2",
            refresh_token_hash="fam_hash_2",
            started_at=now,
            last_activity_at=now,
            expires_at=now + timedelta(days=1),
        )
        db.add_all([s1, s2])
        db.flush()
        fid = uuid4()
        assign_token_family_id(db, session_id=s1.id, token_family_id=fid)
        assign_token_family_id(db, session_id=s2.id, token_family_id=fid)
        db.commit()

        revoked_count = revoke_session_family(
            db,
            token_family_id=fid,
            actor_user_id=admin_id,
        )
        db.commit()
        assert revoked_count == 2
        revoked_s1 = db.get(UserSession, s1.id)
        revoked_s2 = db.get(UserSession, s2.id)
        assert revoked_s1 is not None and revoked_s1.ended_at is not None
        assert revoked_s2 is not None and revoked_s2.ended_at is not None

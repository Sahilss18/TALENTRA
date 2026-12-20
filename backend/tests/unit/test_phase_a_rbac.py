"""Tests for Phase A: canonical permission catalog, idempotent bootstrap & RBAC admin APIs."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from tests.unit.test_auth_phase3 import _build_sqlite_test_meta

from app.core.config import Settings, get_settings
from app.core.passwords import hash_password
from app.core.permissions import (
    CANONICAL_SYSTEM_ROLES,
    PERM_MASTER_WRITE,
    PERM_ORG_MEMBER_MANAGE,
    PERM_ORG_MEMBER_READ,
    PERM_ROLE_ASSIGN,
    PERM_ROLE_MANAGE,
    PERM_ROLE_READ,
    PERM_USER_MANAGE,
    PERMISSION_CATALOG,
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
from app.services.rbac_admin_service import bootstrap_rbac

TEST_JWT_SECRET = "a" * 64


@pytest.fixture()
def rbac_env():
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
    session_factory = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    cfg = Settings(_env_file=None, app_env="test", jwt_secret=TEST_JWT_SECRET)
    app = create_app(settings=cfg, db_manager=DatabaseManager(cfg))

    def _override_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: cfg

    with TestClient(app) as client:
        yield client, session_factory

    engine.dispose()


def _create_user(
    db: Session,
    email: str,
    password: str = "StrongPass!123",
    status: str = "active",
) -> UserAccount:
    u = UserAccount(email=email, display_name=email.split("@")[0], account_status=status)
    db.add(u)
    db.flush()
    db.add(
        Credential(
            user_account_id=u.id,
            credential_type="password",
            password_hash=hash_password(password),
        )
    )
    db.commit()
    return u


def _login(
    client: TestClient,
    email: str,
    password: str = "StrongPass!123",
    org_id: int | None = None,
) -> dict[str, str]:
    body: dict[str, object] = {
        "email": email,
        "password": password,
        "device_identifier": f"dev-{email}",
    }
    if org_id is not None:
        body["organisation_id"] = org_id
    r = client.post("/api/v1/auth/login", json=body)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_bootstrap_rbac_dry_run_and_idempotent_apply(rbac_env):
    _client, sf = rbac_env
    with sf() as db:
        # Custom role & permission must survive bootstrap untouched.
        db.add(Permission(code="custom:feature", description="Custom"))
        db.add(Role(code="custom_ops", name="Custom Ops", is_system_role=False))
        db.commit()

        dry = bootstrap_rbac(db, dry_run=True)
        assert dry.dry_run is True
        assert len(dry.permissions_created) == len(PERMISSION_CATALOG)
        assert len(dry.roles_created) == len(CANONICAL_SYSTEM_ROLES)
        # Dry run rolled back.
        sa_role = db.execute(select(Role).where(Role.code == "super_admin")).scalar_one_or_none()
        assert sa_role is None

        applied = bootstrap_rbac(db, dry_run=False)
        assert applied.dry_run is False
        assert len(applied.permissions_created) == len(PERMISSION_CATALOG)
        assert len(applied.roles_created) == len(CANONICAL_SYSTEM_ROLES)
        custom_perm = db.execute(
            select(Permission).where(Permission.code == "custom:feature")
        ).scalar_one_or_none()
        custom_role = db.execute(
            select(Role).where(Role.code == "custom_ops")
        ).scalar_one_or_none()
        assert custom_perm is not None
        assert custom_role is not None

        # Second apply is fully idempotent.
        second = bootstrap_rbac(db, dry_run=False)
        assert second.permissions_created == []
        assert second.roles_created == []
        assert second.role_permissions_created == 0


def test_bootstrap_detects_system_role_conflict(rbac_env):
    _client, sf = rbac_env
    with sf() as db:
        db.add(Role(code="super_admin", name="Hijacked", is_system_role=False))
        db.commit()
        summary = bootstrap_rbac(db, dry_run=True)
        assert any("super_admin" in c and "is_system_role=False" in c for c in summary.conflicts)


def test_rbac_admin_api_guards_system_roles_escalation_and_last_admin(rbac_env):
    client, sf = rbac_env
    with sf() as db:
        bootstrap_rbac(db, dry_run=False)
        admin = _create_user(db, "super@example.com")
        other = _create_user(db, "member@example.com")
        org_admin = _create_user(db, "orgadmin@example.com")
        super_role = db.execute(select(Role).where(Role.code == "super_admin")).scalar_one()
        org_role = db.execute(select(Role).where(Role.code == "account_admin")).scalar_one()
        db.add(UserRole(user_account_id=admin.id, role_id=super_role.id, organisation_id=None))
        db.add(UserRole(user_account_id=org_admin.id, role_id=org_role.id, organisation_id=10))
        db.commit()
        admin_id, other_id, super_role_id = admin.id, other.id, super_role.id

    headers = _login(client, "super@example.com")
    org_headers = _login(client, "orgadmin@example.com", org_id=10)

    # Org admin cannot hit global RBAC endpoints.
    assert client.get("/api/v1/admin/rbac/roles", headers=org_headers).status_code == 403

    # Global admin lists permissions & roles.
    assert client.get("/api/v1/admin/rbac/permissions", headers=headers).status_code == 200
    roles_resp = client.get("/api/v1/admin/rbac/roles", headers=headers)
    assert roles_resp.status_code == 200
    assert roles_resp.json()["meta"]["total"] >= len(CANONICAL_SYSTEM_ROLES)

    # System role mutation blocked.
    upd_sys = client.patch(
        f"/api/v1/admin/rbac/roles/{super_role_id}",
        json={"name": "New"},
        headers=headers,
    )
    assert upd_sys.status_code == 403
    assert (
        client.post(
            f"/api/v1/admin/rbac/roles/{super_role_id}/permissions",
            json={"permission_code": PERM_MASTER_WRITE},
            headers=headers,
        ).status_code
        == 403
    )

    # Create custom role, update it, assign permission.
    cr = client.post(
        "/api/v1/admin/rbac/roles",
        json={"code": "audit_viewer", "name": "Audit Viewer"},
        headers=headers,
    )
    assert cr.status_code == 201, cr.text
    custom_id = cr.json()["id"]
    assert (
        client.patch(
            f"/api/v1/admin/rbac/roles/{custom_id}",
            json={"name": "Audit Reader"},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/admin/rbac/roles/{custom_id}/permissions",
            json={"permission_code": PERM_ORG_MEMBER_READ},
            headers=headers,
        ).status_code
        == 201
    )

    # Self-promotion blocked.
    assert (
        client.post(
            f"/api/v1/admin/rbac/users/{admin_id}/roles",
            json={"role_code": "audit_viewer"},
            headers=headers,
        ).status_code
        == 403
    )

    # Assign custom role to another user, duplicate blocked.
    ar = client.post(
        f"/api/v1/admin/rbac/users/{other_id}/roles",
        json={"role_code": "audit_viewer", "organisation_id": None},
        headers=headers,
    )
    assert ar.status_code == 201, ar.text
    ur_id = ar.json()["id"]
    assert (
        client.post(
            f"/api/v1/admin/rbac/users/{other_id}/roles",
            json={"role_code": "audit_viewer", "organisation_id": None},
            headers=headers,
        ).status_code
        == 409
    )

    # Global-only permission cannot be assigned inside org scope.
    global_only_custom = client.post(
        "/api/v1/admin/rbac/roles",
        json={"code": "sneaky_global", "name": "Sneaky Global"},
        headers=headers,
    ).json()["id"]
    client.post(
        f"/api/v1/admin/rbac/roles/{global_only_custom}/permissions",
        json={"permission_code": PERM_USER_MANAGE},
        headers=headers,
    )
    assert (
        client.post(
            f"/api/v1/admin/rbac/users/{other_id}/roles",
            json={"role_code": "sneaky_global", "organisation_id": 10},
            headers=headers,
        ).status_code
        == 403
    )

    # Last active global user:manage admin cannot revoke own role.
    with sf() as db:
        admin_ur_id = db.execute(
            select(UserRole.id).where(
                UserRole.user_account_id == admin_id,
                UserRole.organisation_id.is_(None),
            )
        ).scalar_one()
    assert (
        client.delete(
            f"/api/v1/admin/rbac/users/{admin_id}/roles/{admin_ur_id}",
            headers=headers,
        ).status_code
        == 409
    )

    # Revoke custom assignment succeeds and writes audit records.
    assert (
        client.delete(
            f"/api/v1/admin/rbac/users/{other_id}/roles/{ur_id}",
            headers=headers,
        ).status_code
        == 204
    )

    # Escalation blocked: limited role:assign/role:manage user cannot grant user:manage.
    with sf() as db:
        limited = _create_user(db, "limited@example.com")
        lrole = Role(code="limited_rbac", name="Limited RBAC", is_system_role=False)
        db.add(lrole)
        db.flush()
        for pc in (PERM_ROLE_READ, PERM_ROLE_MANAGE, PERM_ROLE_ASSIGN, PERM_ORG_MEMBER_MANAGE):
            perm = db.execute(select(Permission).where(Permission.code == pc)).scalar_one()
            db.add(RolePermission(role_id=lrole.id, permission_id=perm.id))
        db.add(UserRole(user_account_id=limited.id, role_id=lrole.id, organisation_id=None))
        db.commit()
    limited_headers = _login(client, "limited@example.com")
    assert (
        client.post(
            f"/api/v1/admin/rbac/roles/{custom_id}/permissions",
            json={"permission_code": PERM_USER_MANAGE},
            headers=limited_headers,
        ).status_code
        == 403
    )

    with sf() as db:
        actions = set(db.execute(select(AuditEvent.action_code)).scalars().all())
        assert "rbac.role.created" in actions
        assert "rbac.user_role.assigned" in actions
        assert "rbac.user_role.revoked" in actions


def test_cannot_poison_org_assigned_role_with_global_permission(rbac_env):
    client, sf = rbac_env
    with sf() as db:
        bootstrap_rbac(db, dry_run=False)
        admin = _create_user(db, "poison_admin@example.com")
        member = _create_user(db, "poison_member@example.com")
        super_role = db.execute(select(Role).where(Role.code == "super_admin")).scalar_one()
        org_custom = Role(code="org_helper", name="Org Helper", is_system_role=False)
        db.add(org_custom)
        db.flush()
        db.add(UserRole(user_account_id=admin.id, role_id=super_role.id, organisation_id=None))
        db.add(UserRole(user_account_id=member.id, role_id=org_custom.id, organisation_id=42))
        db.commit()
        org_custom_id = org_custom.id

    headers = _login(client, "poison_admin@example.com")
    resp = client.post(
        f"/api/v1/admin/rbac/roles/{org_custom_id}/permissions",
        json={"permission_code": PERM_USER_MANAGE},
        headers=headers,
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "role_in_org_scope"

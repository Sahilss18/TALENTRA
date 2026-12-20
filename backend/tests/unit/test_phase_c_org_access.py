"""Tests for Phase C: organisation membership, tenant isolation, and invitations."""

from __future__ import annotations

import re
from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from tests.unit.test_auth_phase3 import _build_sqlite_test_meta

from app.core.config import Settings, get_settings
from app.core.passwords import hash_password
from app.database.mixins import install_immutability_guard
from app.database.session import DatabaseManager, get_db
from app.main import create_app
from app.models import Credential, Role, UserAccount, UserRole
from app.models.extensions import ExtensionsBase
from app.services.email_service import CapturingEmailProvider, get_email_provider
from app.services.rbac_admin_service import bootstrap_rbac

TEST_JWT_SECRET = "c" * 64
_TOKEN_RE = re.compile(r"\n\n([A-Za-z0-9_\-]{30,})\n")


@pytest.fixture()
def org_env():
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

    meta = _build_sqlite_test_meta()
    for table in ExtensionsBase.metadata.tables.values():
        copied = table.to_metadata(meta)
        for col in copied.columns:
            if (
                col.server_default is not None
                and hasattr(col.server_default, "arg")
                and "::jsonb" in str(col.server_default.arg)
            ):
                col.server_default = None
    meta.create_all(engine)

    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    cfg = Settings(_env_file=None, app_env="test", jwt_secret=TEST_JWT_SECRET)
    mail = CapturingEmailProvider()
    app = create_app(settings=cfg, db_manager=DatabaseManager(cfg))

    def _override_db() -> Generator[Session, None, None]:
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_email_provider] = lambda: mail

    with TestClient(app) as client:
        yield client, sf, mail

    engine.dispose()


def _user(
    db: Session,
    email: str,
    *,
    verified: bool = True,
) -> UserAccount:
    u = UserAccount(
        email=email,
        display_name=email.split("@")[0],
        account_status="active",
        email_verified_at=datetime.now(UTC) if verified else None,
    )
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


def _login(client: TestClient, email: str, org_id: int | None = None) -> dict[str, str]:
    body: dict[str, object] = {
        "email": email,
        "password": "StrongPass!123",
        "device_identifier": f"d-{email}",
    }
    if org_id is not None:
        body["organisation_id"] = org_id
    r = client.post("/api/v1/auth/login", json=body)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_org_membership_tenant_isolation_and_invitations(org_env):
    client, sf, mail = org_env
    with sf() as db:
        bootstrap_rbac(db, dry_run=False)
        org1_admin = _user(db, "admin1@example.com")
        org2_admin = _user(db, "admin2@example.com")
        member = _user(db, "recruiter@example.com")
        invitee = _user(db, "invitee@example.com")
        acct_admin_role = db.execute(select(Role).where(Role.code == "account_admin")).scalar_one()
        db.add(
            UserRole(user_account_id=org1_admin.id, role_id=acct_admin_role.id, organisation_id=101)
        )
        db.add(
            UserRole(user_account_id=org2_admin.id, role_id=acct_admin_role.id, organisation_id=202)
        )
        db.commit()
        org1_admin_id, member_id, invitee_id = org1_admin.id, member.id, invitee.id

    h1 = _login(client, "admin1@example.com", org_id=101)
    h2 = _login(client, "admin2@example.com", org_id=202)
    h_inv = _login(client, "invitee@example.com")

    # Org 1 admin adds member to org 101.
    add = client.post(
        "/api/v1/organisations/101/members",
        json={"user_account_id": member_id, "role_code": "recruiter"},
        headers=h1,
    )
    assert add.status_code == 201, add.text
    assert "recruiter" in add.json()["roles"]

    # Org 1 admin CANNOT assign global-only role `super_admin` inside org 101.
    assert (
        client.post(
            "/api/v1/organisations/101/roles",
            json={"user_account_id": member_id, "role_code": "super_admin"},
            headers=h1,
        ).status_code
        == 403
    )

    # Tenant isolation: org 2 admin CANNOT view or modify org 101.
    assert client.get("/api/v1/organisations/101/members", headers=h2).status_code == 403
    assert (
        client.get(f"/api/v1/organisations/101/members/{member_id}", headers=h2).status_code == 403
    )
    assert (
        client.delete(f"/api/v1/organisations/101/members/{member_id}", headers=h2).status_code
        == 403
    )

    # Self-removal blocked for org admin.
    assert (
        client.delete(f"/api/v1/organisations/101/members/{org1_admin_id}", headers=h1).status_code
        == 409
    )

    # Invitation lifecycle (token never returned in API response).
    inv = client.post(
        "/api/v1/organisations/101/invitations",
        json={"invitee_email": "invitee@example.com", "role_code": "recruiter"},
        headers=h1,
    )
    assert inv.status_code == 201, inv.text
    assert "token" not in inv.json()
    match = _TOKEN_RE.search(mail.sent[0].body_text)
    assert match is not None
    raw_token = match.group(1)

    # Wrong user cannot accept someone else's invitation.
    h_member = _login(client, "recruiter@example.com")
    wrong_acc = client.post(
        "/api/v1/organisations/invitations/accept",
        json={"token": raw_token},
        headers=h_member,
    )
    assert wrong_acc.status_code == 403

    # Right user accepts; duplicate accept rejected; membership created.
    acc = client.post(
        "/api/v1/organisations/invitations/accept",
        json={"token": raw_token},
        headers=h_inv,
    )
    assert acc.status_code == 200
    assert acc.json()["status"] == "accepted"
    dup_acc = client.post(
        "/api/v1/organisations/invitations/accept",
        json={"token": raw_token},
        headers=h_inv,
    )
    assert dup_acc.status_code == 409

    detail = client.get(f"/api/v1/organisations/101/members/{invitee_id}", headers=h1)
    assert detail.status_code == 200
    assert "recruiter" in detail.json()["roles"]

    # Remove member succeeds.
    assert (
        client.delete(f"/api/v1/organisations/101/members/{member_id}", headers=h1).status_code
        == 204
    )
    assert (
        client.get(f"/api/v1/organisations/101/members/{member_id}", headers=h1).status_code == 404
    )


def test_unverified_account_cannot_accept_organisation_invitation(org_env):
    client, sf, mail = org_env
    with sf() as db:
        bootstrap_rbac(db, dry_run=False)
        org_admin = _user(db, "verified_admin@example.com", verified=True)
        unverified = _user(db, "unverified_invitee@example.com", verified=False)
        acct_admin_role = db.execute(select(Role).where(Role.code == "account_admin")).scalar_one()
        db.add(
            UserRole(user_account_id=org_admin.id, role_id=acct_admin_role.id, organisation_id=303)
        )
        db.commit()
        unverified_id = unverified.id

    h_admin = _login(client, "verified_admin@example.com", org_id=303)
    h_unverified = _login(client, "unverified_invitee@example.com")

    inv = client.post(
        "/api/v1/organisations/303/invitations",
        json={"invitee_email": "unverified_invitee@example.com", "role_code": "recruiter"},
        headers=h_admin,
    )
    assert inv.status_code == 201, inv.text
    inv_id = inv.json()["id"]
    match = _TOKEN_RE.search(mail.sent[0].body_text)
    assert match is not None
    raw_token = match.group(1)

    # Active but unverified email CANNOT accept invitation; token remains unconsumed/pending.
    blocked = client.post(
        "/api/v1/organisations/invitations/accept",
        json={"token": raw_token},
        headers=h_unverified,
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "email_not_verified"
    member_check = client.get(
        f"/api/v1/organisations/303/members/{unverified_id}",
        headers=h_admin,
    )
    assert member_check.status_code == 404

    invs = client.get("/api/v1/organisations/303/invitations", headers=h_admin).json()["items"]
    assert next(i for i in invs if i["id"] == inv_id)["status"] == "pending"

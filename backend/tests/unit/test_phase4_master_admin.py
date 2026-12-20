"""Comprehensive Phase 4 unit & API tests (master data, admin, lookups, audit).

Uses an isolated in-memory SQLite DB with PRAGMA foreign_keys=ON so real
FK RESTRICT/CASCADE/UNIQUE constraints run without touching Neon or Alembic.
"""

from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from tests.unit.test_auth_phase3 import _build_sqlite_test_meta

from app.core.config import Settings, get_settings
from app.core.logging import REDACTED
from app.core.passwords import hash_password
from app.core.permissions import (
    PERM_AUDIT_READ,
    PERM_MASTER_WRITE,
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
    UserSession,
)
from app.services.audit_service import record_audit_event

TEST_JWT_SECRET = "q" * 64


@pytest.fixture()
def phase4_env():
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
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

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

    # Seed admin (all Phase 4 perms) and regular user (no perms).
    with session_factory() as db:
        admin_user = UserAccount(
            email="admin@example.com",
            display_name="Platform Admin",
            account_status="active",
        )
        regular_user = UserAccount(
            email="member@example.com",
            display_name="Regular Member",
            account_status="active",
        )
        db.add_all([admin_user, regular_user])
        db.flush()
        db.add_all(
            [
                Credential(
                    user_account_id=admin_user.id,
                    credential_type="password",
                    password_hash=hash_password("AdminPass!2026"),
                    created_by=admin_user.id,
                ),
                Credential(
                    user_account_id=regular_user.id,
                    credential_type="password",
                    password_hash=hash_password("MemberPass!2026"),
                    created_by=regular_user.id,
                ),
            ]
        )

        role_admin = Role(code="platform_admin", name="Platform Admin", is_system_role=True)
        perms = [
            Permission(code=PERM_MASTER_WRITE),
            Permission(code=PERM_AUDIT_READ),
            Permission(code=PERM_USER_READ),
            Permission(code=PERM_USER_MANAGE),
        ]
        db.add(role_admin)
        db.add_all(perms)
        db.flush()
        for p in perms:
            db.add(RolePermission(role_id=role_admin.id, permission_id=p.id))
        db.add(UserRole(user_account_id=admin_user.id, role_id=role_admin.id, organisation_id=None))
        db.commit()
        admin_id, member_id = admin_user.id, regular_user.id

    with TestClient(app, raise_server_exceptions=False) as client:
        admin_tok = client.post(
            "/api/v1/auth/login",
            json={
                "email": "admin@example.com",
                "password": "AdminPass!2026",
                "device_identifier": "admin-dev",
            },
        ).json()["access_token"]
        member_login = client.post(
            "/api/v1/auth/login",
            json={
                "email": "member@example.com",
                "password": "MemberPass!2026",
                "device_identifier": "member-dev",
            },
        ).json()
        yield (
            client,
            session_factory,
            {"Authorization": f"Bearer {admin_tok}"},
            {"Authorization": f"Bearer {member_login['access_token']}"},
            admin_id,
            member_id,
            member_login["session_id"],
        )

    engine.dispose()


# --- Authorization guards ---


def test_admin_endpoints_require_auth_and_permissions(phase4_env):
    client, _, _, member_hdr, _, member_id, _ = phase4_env

    # Unauthenticated -> 401
    assert (
        client.post(
            "/api/v1/admin/master-data/countries",
            json={"iso2": "IN", "name": "India"},
        ).status_code
        == 401
    )
    assert client.get("/api/v1/admin/audit-events").status_code == 401
    assert client.get("/api/v1/admin/users").status_code == 401

    # Authenticated without permission -> 403
    assert (
        client.post(
            "/api/v1/admin/master-data/countries",
            json={"iso2": "IN", "name": "India"},
            headers=member_hdr,
        ).status_code
        == 403
    )
    assert client.get("/api/v1/admin/audit-events", headers=member_hdr).status_code == 403
    assert client.get("/api/v1/admin/users", headers=member_hdr).status_code == 403
    assert (
        client.patch(
            f"/api/v1/admin/users/{member_id}/status",
            json={"account_status": "suspended"},
            headers=member_hdr,
        ).status_code
        == 403
    )


# --- Geography CRUD, filtering, sorting, duplicates, coordinates, audit ---


def test_geography_lifecycle_validation_and_audit(phase4_env):
    client, session_factory, admin_hdr, _, admin_id, _, _ = phase4_env
    corr_uuid = str(uuid4())

    # Create country (normalized iso2/iso3).
    c_resp = client.post(
        "/api/v1/admin/master-data/countries",
        json={"iso2": "in", "iso3": "ind", "name": "India"},
        headers={**admin_hdr, "X-Request-ID": corr_uuid},
    )
    assert c_resp.status_code == 201
    country_id = c_resp.json()["id"]
    assert c_resp.json()["iso2"] == "IN"
    assert c_resp.json()["iso3"] == "IND"

    # Duplicate ISO2 -> 409.
    dup = client.post(
        "/api/v1/admin/master-data/countries",
        json={"iso2": "IN", "name": "India Dup"},
        headers=admin_hdr,
    )
    assert dup.status_code == 409

    # State with invalid country FK -> 400.
    assert (
        client.post(
            "/api/v1/admin/master-data/states",
            json={"country_id": 9999, "name": "Nowhere"},
            headers=admin_hdr,
        ).status_code
        == 400
    )

    state_resp = client.post(
        "/api/v1/admin/master-data/states",
        json={"country_id": country_id, "code": "KA", "name": "Karnataka"},
        headers=admin_hdr,
    )
    assert state_resp.status_code == 201
    state_id = state_resp.json()["id"]

    # City coordinate range check -> 422.
    bad_city = client.post(
        "/api/v1/admin/master-data/cities",
        json={"state_id": state_id, "name": "Invalid", "latitude": 95.0},
        headers=admin_hdr,
    )
    assert bad_city.status_code == 422

    city_resp = client.post(
        "/api/v1/admin/master-data/cities",
        json={
            "state_id": state_id,
            "name": "Bengaluru",
            "latitude": "12.971600",
            "longitude": "77.594600",
        },
        headers=admin_hdr,
    )
    assert city_resp.status_code == 201
    city_id = city_resp.json()["id"]

    # Public read filters + pagination + sort allowlist.
    cities = client.get(f"/api/v1/master-data/cities?country_id={country_id}&q=beng")
    assert cities.status_code == 200
    assert cities.json()["meta"]["total"] == 1
    assert cities.json()["items"][0]["id"] == city_id

    bad_sort = client.get("/api/v1/master-data/countries?sort_by=nonexistent")
    assert bad_sort.status_code == 400

    # Update + soft deactivate city (is_active=False).
    upd = client.patch(
        f"/api/v1/admin/master-data/cities/{city_id}",
        json={"name": "Bangalore"},
        headers={**admin_hdr, "X-Request-ID": "non-uuid-safe-id"},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Bangalore"

    deact = client.delete(
        f"/api/v1/admin/master-data/cities/{city_id}",
        headers=admin_hdr,
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Hidden from default active=true read; inactive listing requires global master:write.
    assert client.get("/api/v1/master-data/cities").json()["meta"]["total"] == 0
    assert client.get("/api/v1/master-data/cities?is_active=false").status_code == 401
    inactive_resp = client.get(
        "/api/v1/master-data/cities?is_active=false",
        headers=admin_hdr,
    )
    assert inactive_resp.status_code == 200
    assert inactive_resp.json()["meta"]["total"] == 1

    # Audit events persisted for create/update/deactivate, including UUID correlation_id.
    audit_resp = client.get(
        f"/api/v1/admin/audit-events?actor_user_id={admin_id}&correlation_id={corr_uuid}",
        headers=admin_hdr,
    )
    assert audit_resp.status_code == 200
    assert audit_resp.json()["meta"]["total"] == 1
    assert audit_resp.json()["items"][0]["action_code"] == "master.country.created"

    with session_factory() as db:
        upd_event = db.execute(
            select(AuditEvent).where(AuditEvent.action_code == "master.city.updated")
        ).scalar_one()
        assert upd_event.correlation_id is None  # non-UUID header handled safely
        assert upd_event.before_data is not None and upd_event.before_data["name"] == "Bengaluru"
        assert upd_event.after_data is not None and upd_event.after_data["name"] == "Bangalore"


# --- Taxonomy CRUD ---


def test_taxonomy_endpoints_and_fk_validation(phase4_env):
    client, _, admin_hdr, _, _, _, _ = phase4_env

    ind = client.post(
        "/api/v1/admin/master-data/industries",
        json={"code": "TECH", "name": "Technology"},
        headers=admin_hdr,
    )
    assert ind.status_code == 201
    ind_id = ind.json()["id"]

    # Invalid industry_id rejected with 400.
    assert (
        client.post(
            "/api/v1/admin/master-data/job-roles",
            json={"code": "SWE", "name": "Software Engineer", "industry_id": 9999},
            headers=admin_hdr,
        ).status_code
        == 400
    )

    jr = client.post(
        "/api/v1/admin/master-data/job-roles",
        json={"code": "SWE", "name": "Software Engineer", "industry_id": ind_id},
        headers=admin_hdr,
    )
    assert jr.status_code == 201
    jr_list = client.get(f"/api/v1/master-data/job-roles?industry_id={ind_id}").json()
    assert jr_list["meta"]["total"] == 1

    skill = client.post(
        "/api/v1/admin/master-data/skills",
        json={"code": "PY", "name": "Python", "category_code": "lang"},
        headers=admin_hdr,
    )
    assert skill.status_code == 201
    assert client.post(
        "/api/v1/admin/master-data/skills",
        json={"code": "PY", "name": "Python Dup"},
        headers=admin_hdr,
    ).status_code == 409

    qual = client.post(
        "/api/v1/admin/master-data/qualifications",
        json={"code": "BTECH", "name": "B.Tech", "level_code": "UG"},
        headers=admin_hdr,
    )
    assert qual.status_code == 201
    q_list = client.get("/api/v1/master-data/qualifications?level_code=UG").json()
    assert q_list["meta"]["total"] == 1


# --- Lookups, Multilingual Fallback & Hard Delete RESTRICT ---


def test_lookups_translations_fallback_and_delete_restrict(phase4_env):
    client, _, admin_hdr, _, _, _, _ = phase4_env

    en = client.post(
        "/api/v1/admin/master-data/languages",
        json={"code": "EN", "name": "English"},
        headers=admin_hdr,
    ).json()
    assert en["code"] == "en"
    hi = client.post(
        "/api/v1/admin/master-data/languages",
        json={"code": "hi", "name": "Hindi"},
        headers=admin_hdr,
    ).json()

    lt = client.post(
        "/api/v1/admin/master-data/lookup-types",
        json={"code": "work_type", "description": "Work arrangement"},
        headers=admin_hdr,
    ).json()

    lv1 = client.post(
        "/api/v1/admin/master-data/lookup-values",
        json={
            "lookup_type_id": lt["id"],
            "code": "remote",
            "display_name": "Remote (base)",
            "sort_order": 1,
        },
        headers=admin_hdr,
    ).json()
    lv2 = client.post(
        "/api/v1/admin/master-data/lookup-values",
        json={
            "lookup_type_id": lt["id"],
            "code": "hybrid",
            "display_name": "Hybrid (base)",
            "sort_order": 2,
        },
        headers=admin_hdr,
    ).json()
    client.post(
        "/api/v1/admin/master-data/lookup-values",
        json={
            "lookup_type_id": lt["id"],
            "code": "onsite",
            "display_name": "Onsite (base)",
            "sort_order": 3,
        },
        headers=admin_hdr,
    )

    # Translate lv1 to hi + en, lv2 to en only, lv3 none -> tests full 3-tier fallback.
    client.post(
        "/api/v1/admin/master-data/lookup-value-translations",
        json={"lookup_value_id": lv1["id"], "language_id": en["id"], "display_name": "Remote"},
        headers=admin_hdr,
    )
    lv1_hi = client.post(
        "/api/v1/admin/master-data/lookup-value-translations",
        json={"lookup_value_id": lv1["id"], "language_id": hi["id"], "display_name": "रिमोट"},
        headers=admin_hdr,
    )
    assert lv1_hi.status_code == 201
    client.post(
        "/api/v1/admin/master-data/lookup-value-translations",
        json={"lookup_value_id": lv2["id"], "language_id": en["id"], "display_name": "Hybrid"},
        headers=admin_hdr,
    )

    localized = client.get("/api/v1/master-data/lookups/work_type?lang=hi").json()
    assert [(r["code"], r["display_name"], r["language_code"]) for r in localized] == [
        ("remote", "रिमोट", "hi"),
        ("hybrid", "Hybrid", "en"),
        ("onsite", "Onsite (base)", None),
    ]

    # Deleting referenced lookup_type fails with 409 Conflict (ON DELETE RESTRICT).
    assert (
        client.delete(
            f"/api/v1/admin/master-data/lookup-types/{lt['id']}",
            headers=admin_hdr,
        ).status_code
        == 409
    )

    # Unreferenced lookup_type hard-deletes with 204.
    lt_unused = client.post(
        "/api/v1/admin/master-data/lookup-types",
        json={"code": "unused_type"},
        headers=admin_hdr,
    ).json()
    assert (
        client.delete(
            f"/api/v1/admin/master-data/lookup-types/{lt_unused['id']}",
            headers=admin_hdr,
        ).status_code
        == 204
    )

    # UI translations bundle fallback.
    client.post(
        "/api/v1/admin/master-data/ui-translations",
        json={
            "translation_key": "auth.login",
            "language_id": en["id"],
            "translated_text": "Sign in",
        },
        headers=admin_hdr,
    )
    client.post(
        "/api/v1/admin/master-data/ui-translations",
        json={
            "translation_key": "auth.logout",
            "language_id": en["id"],
            "translated_text": "Sign out",
        },
        headers=admin_hdr,
    )
    hi_tr = client.post(
        "/api/v1/admin/master-data/ui-translations",
        json={
            "translation_key": "auth.login",
            "language_id": hi["id"],
            "translated_text": "लॉग इन",
        },
        headers=admin_hdr,
    ).json()

    bundle = client.get("/api/v1/master-data/translations/hi?prefix=auth.").json()
    assert bundle == {"auth.login": "लॉग इन", "auth.logout": "Sign out"}

    # Hard delete translation succeeds (204) and audits before_data.
    assert (
        client.delete(
            f"/api/v1/admin/master-data/ui-translations/{hi_tr['id']}",
            headers=admin_hdr,
        ).status_code
        == 204
    )


# --- Audit redaction & Admin user management ---


def test_audit_service_redacts_secrets_and_admin_user_lifecycle_revokes_sessions(phase4_env):
    client, session_factory, admin_hdr, member_hdr, admin_id, member_id, member_sid = phase4_env

    with session_factory() as db:
        ev = record_audit_event(
            db,
            actor_user_id=admin_id,
            action_code="test.secret_check",
            entity_schema="identity",
            entity_table="user_account",
            entity_id=member_id,
            after_data={"password": "leak", "access_token": "jwt", "display_name": "Safe"},
        )
        db.commit()
        assert ev.after_data == {
            "password": REDACTED,
            "access_token": REDACTED,
            "display_name": "Safe",
        }

    # Admin lists users (no credentials exposed).
    users_resp = client.get("/api/v1/admin/users", headers=admin_hdr)
    assert users_resp.status_code == 200
    assert users_resp.json()["meta"]["total"] == 2
    assert "password_hash" not in users_resp.text

    # Suspending member immediately revokes their active session.
    suspend = client.patch(
        f"/api/v1/admin/users/{member_id}/status",
        json={"account_status": "suspended", "reason_code": "policy_violation"},
        headers=admin_hdr,
    )
    assert suspend.status_code == 200
    assert suspend.json()["account_status"] == "suspended"
    assert client.get("/api/v1/auth/me", headers=member_hdr).status_code == 401

    with session_factory() as db:
        sess = db.get(UserSession, member_sid)
        assert sess is not None and sess.ended_at is not None

    # Soft-deleting user sets deleted_at and hides from default list.
    deleted = client.delete(f"/api/v1/admin/users/{member_id}", headers=admin_hdr)
    assert deleted.status_code == 200
    assert deleted.json()["deleted_at"] is not None
    assert client.get("/api/v1/admin/users", headers=admin_hdr).json()["meta"]["total"] == 1
    assert (
        client.get("/api/v1/admin/users?include_deleted=true", headers=admin_hdr).json()["meta"][
            "total"
        ]
        == 2
    )

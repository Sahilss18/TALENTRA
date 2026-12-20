"""Comprehensive Phase 3 tests for auth, sessions, device limits, and RBAC.

Uses an isolated in-memory SQLite database via schema_translate_map and local
dialect compilation shims ONLY inside tests. Never touches Neon or runs Alembic.
"""

from __future__ import annotations

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    MetaData,
    Table,
    create_engine,
    event,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from app.api.deps import require_permissions
from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError
from app.core.passwords import hash_password
from app.core.tokens import hash_refresh_token
from app.database.mixins import install_immutability_guard
from app.database.session import DatabaseManager, get_db
from app.main import create_app
from app.models import (
    Base,
    Credential,
    Language,
    Licence,
    LoginAttempt,
    Permission,
    RegisteredDevice,
    Role,
    RolePermission,
    SeatAllocation,
    SessionRevocation,
    UserAccount,
    UserRole,
    UserSession,
)
from app.schemas.auth import AuthPrincipal, LoginRequest
from app.services.auth_service import login_user
from app.services.session_service import rotate_refresh_token

TEST_JWT_SECRET = "s" * 48


# Test-only SQLite DDL shims so real PG-typed models can run in isolated memory DB.
@compiles(INET, "sqlite")
def _compile_inet_sqlite(_element, _compiler, **_kw) -> str:
    return "VARCHAR(45)"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_element, _compiler, **_kw) -> str:
    return "TEXT"


@compiles(UUID, "sqlite")
def _compile_uuid_sqlite(_element, _compiler, **_kw) -> str:
    return "VARCHAR(36)"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(_element, _compiler, **_kw) -> str:
    return "INTEGER"


def _build_sqlite_test_meta() -> MetaData:
    """Build an isolated MetaData copy with minimal stubs for deferred cross-schema FKs."""
    test_meta = MetaData()
    for schema_name, tbl_name in (
        ("organisation", "organisation"),
        ("profile", "candidate_profile"),
        ("billing", "subscription"),
    ):
        Table(tbl_name, test_meta, Column("id", BigInteger, primary_key=True), schema=schema_name)
    for sa_table in Base.metadata.tables.values():
        copied = sa_table.to_metadata(test_meta)
        # SQLite does not implement PostgreSQL's `~` regex operator or `::jsonb` casts.
        for constraint in list(copied.constraints):
            if isinstance(constraint, CheckConstraint) and "~" in str(constraint.sqltext):
                copied.constraints.remove(constraint)
        for col in copied.columns:
            default_arg = getattr(col.server_default, "arg", None)
            if default_arg is not None and "::jsonb" in str(default_arg):
                col.server_default.arg = text("'{}'")
    return test_meta


@pytest.fixture()
def phase3_env():
    """Isolated SQLite DB + FastAPI TestClient wired to real Phase 2 models."""
    install_immutability_guard(Session)
    test_meta = _build_sqlite_test_meta()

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
    test_meta.create_all(engine)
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

    # Test-only protected routes verifying RBAC dependencies end to end.
    @app.get("/_test/protected/audit")
    def _protected_audit(
        principal: Annotated[AuthPrincipal, Depends(require_permissions("audit:read"))],
    ):
        return {"user_id": principal.user_id, "org_id": principal.active_org_id}

    @app.get("/_test/protected/orgs/{org_id}/jobs")
    def _protected_org_jobs(
        org_id: int,
        principal: Annotated[
            AuthPrincipal,
            Depends(require_permissions("job:create", org_id_param="org_id")),
        ],
    ):
        return {"user_id": principal.user_id, "org_id": org_id}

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

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, session_factory, cfg

    engine.dispose()


def _seed_user(
    session: Session,
    *,
    email: str = "alice@example.com",
    password: str = "StrongPass!2026",
    account_status: str = "active",
    deleted_at: datetime | None = None,
) -> UserAccount:
    user = UserAccount(
        email=email,
        display_name="Alice Tester",
        account_status=account_status,
        deleted_at=deleted_at,
    )
    session.add(user)
    session.flush()
    session.add(
        Credential(
            user_account_id=user.id,
            credential_type="password",
            password_hash=hash_password(password),
            created_by=user.id,
        )
    )
    session.commit()
    return user


# --- Registration ---


def test_register_success_and_no_sensitive_fields_leaked(phase3_env):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        lang = Language(code="en", name="English")
        db.add(lang)
        db.commit()
        lang_id = lang.id

    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "  NewUser@Example.COM ",
            "password": "StrongPassword!123",
            "display_name": "New User",
            "phone_e164": "+919876543210",
            "phone_country_code": "in",
            "preferred_language_id": lang_id,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "newuser@example.com"
    assert body["account_status"] == "pending"
    assert "password" not in body
    assert "password_hash" not in body

    with session_factory() as db:
        user = db.get(UserAccount, body["id"])
        assert user is not None
        assert user.phone_country_code == "IN"
        cred = db.execute(
            select(Credential).where(Credential.user_account_id == user.id)
        ).scalar_one()
        assert cred.password_hash.startswith("$argon2id$")


def test_register_validation_failures_and_mass_assignment_blocked(phase3_env):
    client, _, _ = phase3_env

    # Mass assignment (extra='forbid') must reject account_status / role_id.
    r_extra = client.post(
        "/api/v1/auth/register",
        json={
            "email": "evil@example.com",
            "password": "StrongPassword!123",
            "display_name": "Evil",
            "account_status": "active",
        },
    )
    assert r_extra.status_code == 422

    # Invalid phone / weak password / bad email.
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "email": "bad-email",
                "password": "StrongPassword!123",
                "display_name": "X",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "email": "ok@example.com",
                "password": "123",
                "display_name": "X",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "email": "ok@example.com",
                "password": "StrongPassword!123",
                "display_name": "X",
                "phone_e164": "9876543210",
            },
        ).status_code
        == 422
    )

    # Duplicate email returns 409.
    first = client.post(
        "/api/v1/auth/register",
        json={
            "email": "dup@example.com",
            "password": "StrongPassword!123",
            "display_name": "First",
        },
    )
    assert first.status_code == 201
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "DUP@example.com",
            "password": "StrongPassword!123",
            "display_name": "Second",
        },
    )
    assert dup.status_code == 409

    # Unknown preferred_language_id returns 400.
    bad_lang = client.post(
        "/api/v1/auth/register",
        json={
            "email": "lang@example.com",
            "password": "StrongPassword!123",
            "display_name": "Lang User",
            "preferred_language_id": 9999,
        },
    )
    assert bad_lang.status_code == 400


# --- Login & anti-enumeration ---


def test_login_success_stores_hashed_refresh_token_and_registers_device(phase3_env):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        _seed_user(db)

    resp = client.post(
        "/api/v1/auth/login",
        json={
            "email": "Alice@Example.com",
            "password": "StrongPass!2026",
            "device_identifier": "laptop-01",
            "device_name": "Alice MacBook",
        },
    )
    assert resp.status_code == 200
    tokens = resp.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 900

    with session_factory() as db:
        sess = db.get(UserSession, tokens["session_id"])
        assert sess is not None
        assert sess.refresh_token_hash != tokens["refresh_token"]
        assert sess.refresh_token_hash == hash_refresh_token(tokens["refresh_token"])
        dev = db.execute(select(RegisteredDevice)).scalar_one()
        assert dev.device_identifier == "laptop-01"
        assert dev.device_name == "Alice MacBook"
        attempt = db.execute(select(LoginAttempt)).scalar_one()
        assert attempt.success is True


def test_login_failures_are_generic_and_prevent_user_enumeration(phase3_env):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        _seed_user(db, email="active@example.com", account_status="active")
        _seed_user(db, email="pending@example.com", account_status="pending")
        _seed_user(db, email="suspended@example.com", account_status="suspended")
        _seed_user(db, email="deleted@example.com", deleted_at=datetime.now(UTC))

    cases = [
        ("unknown@example.com", "StrongPass!2026"),
        ("active@example.com", "WrongPass!2026"),
        ("pending@example.com", "StrongPass!2026"),
        ("suspended@example.com", "StrongPass!2026"),
        ("deleted@example.com", "StrongPass!2026"),
    ]
    responses = []
    for email, pwd in cases:
        r = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": pwd, "device_identifier": "dev-x"},
        )
        assert r.status_code == 401
        responses.append((r.json()["error"]["code"], r.json()["error"]["message"]))

    # Every failure returns the exact same error code and message.
    assert len(set(responses)) == 1
    assert responses[0] == ("invalid_credentials", "Invalid email or password")

    with session_factory() as db:
        attempts = db.execute(select(LoginAttempt)).scalars().all()
        assert len(attempts) == len(cases)
        assert all(not a.success for a in attempts)


def test_login_existing_account_without_password_credential_uses_dummy_verify(
    phase3_env, monkeypatch
):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        user = UserAccount(
            email="nocred@example.com",
            display_name="No Credential User",
            account_status="active",
        )
        db.add(user)
        db.commit()
        user_id = user.id

    calls: list[str] = []
    monkeypatch.setattr(
        "app.services.auth_service.verify_dummy_password",
        lambda pwd: calls.append(pwd),
    )

    resp = client.post(
        "/api/v1/auth/login",
        json={
            "email": "nocred@example.com",
            "password": "AttemptPassword!2026",
            "device_identifier": "dev-nocred",
        },
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_credentials"
    assert resp.json()["error"]["message"] == "Invalid email or password"
    assert calls == ["AttemptPassword!2026"]

    with session_factory() as db:
        attempts = db.execute(select(LoginAttempt)).scalars().all()
        assert len(attempts) == 1
        assert attempts[0].user_account_id == user_id
        assert attempts[0].success is False
        assert attempts[0].failure_reason == "invalid_credentials"


# --- /me, Refresh Rotation, Replay Protection & Logout ---


def test_me_refresh_rotation_reuse_prevention_and_logout(phase3_env):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        user = _seed_user(db)
        user_id = user.id

    # Missing auth header rejected.
    assert client.get("/api/v1/auth/me").status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "dev-1",
        },
    ).json()

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    assert "password_hash" not in me.json()

    # Rotate refresh token.
    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login["refresh_token"]},
    )
    assert refreshed.status_code == 200
    new_pair = refreshed.json()
    assert new_pair["refresh_token"] != login["refresh_token"]

    # Reusing the old refresh token MUST fail.
    reuse = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login["refresh_token"]},
    )
    assert reuse.status_code == 401

    # Logout revokes the session and immediately blocks /me and /refresh.
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_pair['access_token']}"},
    )
    assert logout.status_code == 204
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {new_pair['access_token']}"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": new_pair["refresh_token"]},
        ).status_code
        == 401
    )

    with session_factory() as db:
        revs = db.execute(select(SessionRevocation)).scalars().all()
        assert len(revs) == 1
        assert revs[0].reason_code == "logout"


def test_concurrent_refresh_only_one_request_succeeds(tmp_path: Path):
    """Use a temp file-backed SQLite DB with NullPool so each thread gets its own connection."""
    install_immutability_guard(Session)
    db_file = tmp_path / "concurrent_refresh.db"
    engine = create_engine(
        f"sqlite+pysqlite:///{db_file.as_posix()}",
        connect_args={"timeout": 30},
        poolclass=NullPool,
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
    def _configure_sqlite(dbapi_conn, _connection_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    try:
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

        with session_factory() as db:
            _seed_user(db)
            token_pair = login_user(
                db,
                LoginRequest(
                    email="alice@example.com",
                    password="StrongPass!2026",
                    device_identifier="dev-race",
                ),
                settings=cfg,
            )
            raw_rt = token_pair.refresh_token
            session_id = token_pair.session_id

        barrier = Barrier(2)

        def _attempt_refresh() -> tuple[str, str | None]:
            with session_factory() as db:
                barrier.wait(timeout=10)
                try:
                    _sess, new_rt, _user = rotate_refresh_token(db, raw_rt)
                    db.commit()
                    return ("ok", new_rt)
                except UnauthorizedError:
                    db.rollback()
                    return ("unauthorized", None)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: _attempt_refresh(), range(2)))

        statuses = [status for status, _token in results]
        assert statuses.count("ok") == 1
        assert statuses.count("unauthorized") == 1

        winning_rt = next(tok for status, tok in results if status == "ok")
        assert winning_rt is not None and winning_rt != raw_rt

        # Confirm persisted hash matches ONLY the winning rotated token.
        with session_factory() as db:
            sess = db.get(UserSession, session_id)
            assert sess is not None
            assert sess.refresh_token_hash == hash_refresh_token(winning_rt)
    finally:
        engine.dispose()
        for suffix in ("", "-wal", "-shm"):
            path = Path(f"{db_file}{suffix}")
            if path.exists():
                path.unlink()


def test_disabling_account_invalidates_active_session_immediately(phase3_env):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        user = _seed_user(db)
        user_id = user.id

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "dev-1",
        },
    ).json()

    with session_factory() as db:
        u = db.get(UserAccount, user_id)
        assert u is not None
        u.account_status = "suspended"
        db.commit()

    resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert resp.status_code == 401

    with session_factory() as db:
        sess = db.get(UserSession, login["session_id"])
        assert sess is not None
        assert sess.ended_at is not None
        assert sess.end_reason == "account_inactive"


# --- Device limits & licensing ---


def test_device_limit_enforcement_same_device_relogin_and_revoked_device(phase3_env):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        user = _seed_user(db)
        licence = Licence(subscription_id=101, max_users=5, max_devices_per_user=1, status="active")
        db.add(licence)
        db.flush()
        db.add(SeatAllocation(licence_id=licence.id, user_account_id=user.id))
        db.commit()

    # 1st device succeeds.
    first = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "phone-1",
        },
    )
    assert first.status_code == 200

    # Re-login from the SAME device is allowed.
    same = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "phone-1",
        },
    )
    assert same.status_code == 200

    # 2nd DISTINCT device is blocked with 403 device_limit_reached.
    second = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "laptop-2",
        },
    )
    assert second.status_code == 403
    assert second.json()["error"]["code"] == "device_limit_reached"

    # End both sessions on phone-1 -> laptop-2 can now log in.
    with session_factory() as db:
        sessions = db.execute(select(UserSession)).scalars().all()
        for s in sessions:
            s.ended_at = datetime.now(UTC)
        db.commit()

    allowed = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "laptop-2",
        },
    )
    assert allowed.status_code == 200

    # Revoking device immediately invalidates active session and blocks new login.
    with session_factory() as db:
        dev = db.execute(
            select(RegisteredDevice).where(RegisteredDevice.device_identifier == "laptop-2")
        ).scalar_one()
        dev.revoked_at = datetime.now(UTC)
        db.commit()

    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {allowed.json()['access_token']}"},
        ).status_code
        == 401
    )
    relogin_revoked = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "laptop-2",
        },
    )
    assert relogin_revoked.status_code == 403
    assert relogin_revoked.json()["error"]["code"] == "device_revoked"


# --- RBAC & Cross-user access prevention ---


def test_rbac_global_and_org_scoped_permissions_and_cross_user_isolation(phase3_env):
    client, session_factory, _ = phase3_env
    with session_factory() as db:
        alice = _seed_user(db, email="alice@example.com")
        bob = _seed_user(db, email="bob@example.com")

        p_audit = Permission(code="audit:read")
        p_job = Permission(code="job:create")
        p_sess_read = Permission(code="session:read")
        p_sess_revoke = Permission(code="session:revoke")
        r_admin = Role(code="admin_role", name="Admin")
        r_recruiter = Role(code="recruiter_role", name="Recruiter")
        db.add_all([p_audit, p_job, p_sess_read, p_sess_revoke, r_admin, r_recruiter])
        db.flush()

        db.add_all(
            [
                RolePermission(role_id=r_admin.id, permission_id=p_audit.id),
                RolePermission(role_id=r_admin.id, permission_id=p_sess_read.id),
                RolePermission(role_id=r_admin.id, permission_id=p_sess_revoke.id),
                RolePermission(role_id=r_recruiter.id, permission_id=p_job.id),
                UserRole(user_account_id=alice.id, role_id=r_admin.id, organisation_id=None),
                UserRole(user_account_id=bob.id, role_id=r_recruiter.id, organisation_id=55),
            ]
        )
        db.commit()
        alice_id, bob_id = alice.id, bob.id

    alice_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "alice@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "alice-pc",
        },
    ).json()
    bob_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "bob@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "bob-pc",
            "organisation_id": 55,
        },
    ).json()
    alice_hdr = {"Authorization": f"Bearer {alice_login['access_token']}"}
    bob_hdr = {"Authorization": f"Bearer {bob_login['access_token']}"}

    # Global permission enforcement.
    assert client.get("/_test/protected/audit", headers=alice_hdr).status_code == 200
    assert client.get("/_test/protected/audit", headers=bob_hdr).status_code == 403

    # Org-scoped permission enforcement (Bob has job:create ONLY in org 55).
    assert client.get("/_test/protected/orgs/55/jobs", headers=bob_hdr).status_code == 200
    assert client.get("/_test/protected/orgs/99/jobs", headers=bob_hdr).status_code == 403

    # Spoofing org_id on login is rejected.
    spoof = client.post(
        "/api/v1/auth/login",
        json={
            "email": "bob@example.com",
            "password": "StrongPass!2026",
            "device_identifier": "bob-pc",
            "organisation_id": 99,
        },
    )
    assert spoof.status_code == 403

    # Cross-user session access prevention.
    assert client.get(f"/api/v1/sessions/users/{bob_id}", headers=bob_hdr).status_code == 200
    assert client.get(f"/api/v1/sessions/users/{alice_id}", headers=bob_hdr).status_code == 403
    assert (
        client.post(
            f"/api/v1/sessions/{alice_login['session_id']}/revoke",
            json={"reason_code": "hijack"},
            headers=bob_hdr,
        ).status_code
        == 403
    )

    # Admin with session:read and session:revoke can view & revoke Bob's session.
    bob_sessions = client.get(f"/api/v1/sessions/users/{bob_id}", headers=alice_hdr)
    assert bob_sessions.status_code == 200
    assert "refresh_token_hash" not in bob_sessions.text
    revoke_bob = client.post(
        f"/api/v1/sessions/{bob_login['session_id']}/revoke",
        json={"reason_code": "admin_action"},
        headers=alice_hdr,
    )
    assert revoke_bob.status_code == 204
    assert client.get("/api/v1/auth/me", headers=bob_hdr).status_code == 401

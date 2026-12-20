"""Tests for Phase B: account lifecycle (verification, reset, change-password, lockout)."""

from __future__ import annotations

import re
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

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
from app.models import AuditEvent, Credential, UserAccount, UserSession
from app.models.extensions import AuthToken, ExtensionsBase
from app.services.auth_token_service import hash_one_time_token
from app.services.email_service import CapturingEmailProvider, get_email_provider

TEST_JWT_SECRET = "b" * 64
_TOKEN_RE = re.compile(r"\n\n([A-Za-z0-9_\-]{30,})\n")


def _extract_token(body: str) -> str:
    match = _TOKEN_RE.search(body)
    assert match is not None, f"Token not found in email body: {body!r}"
    return match.group(1)


def _make_env(*, include_extensions: bool = True, max_attempts: int = 3):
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
    if include_extensions:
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
    cfg = Settings(
        _env_file=None,
        app_env="test",
        jwt_secret=TEST_JWT_SECRET,
        auth_lockout_enabled=True,
        auth_lockout_max_attempts=max_attempts,
        auth_lockout_window_minutes=15,
    )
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
    return app, sf, mail, engine


def test_email_verification_and_replay_protection():
    app, sf, mail, engine = _make_env(include_extensions=True)
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "newuser@example.com",
                    "password": "StrongPassword!1",
                    "display_name": "New User",
                },
            )
            assert reg.status_code == 201
            assert reg.json()["account_status"] == "pending"

            # Non-existent email returns same message & status (anti-enumeration).
            missing_res = client.post(
                "/api/v1/auth/resend-verification",
                json={"email": "ghost@example.com"},
            )
            real_res = client.post(
                "/api/v1/auth/resend-verification",
                json={"email": "newuser@example.com"},
            )
            assert missing_res.status_code == real_res.status_code == 200
            assert missing_res.json() == real_res.json()
            assert len(mail.sent) == 1

            raw_token = _extract_token(mail.sent[0].body_text)
            # Only SHA-256 hash stored at rest.
            with sf() as db:
                tok = db.execute(select(AuthToken)).scalar_one()
                assert tok.token_hash == hash_one_time_token(raw_token)
                assert tok.token_hash != raw_token

            verify = client.post("/api/v1/auth/verify-email", json={"token": raw_token})
            assert verify.status_code == 200
            assert verify.json()["account_status"] == "active"

            # Replay rejected.
            replay = client.post("/api/v1/auth/verify-email", json={"token": raw_token})
            assert replay.status_code == 401
    finally:
        engine.dispose()


def test_missing_extension_table_returns_503():
    app, _sf, _mail, engine = _make_env(include_extensions=False)
    try:
        with TestClient(app) as client:
            r = client.post("/api/v1/auth/forgot-password", json={"email": "x@example.com"})
            assert r.status_code == 503
            assert r.json()["error"]["code"] == "migration_required"
    finally:
        engine.dispose()


def test_password_reset_revokes_all_sessions_and_expiry_enforced():
    app, sf, mail, engine = _make_env(include_extensions=True)
    try:
        with sf() as db:
            u = UserAccount(
                email="reset@example.com", display_name="Reset", account_status="active"
            )
            db.add(u)
            db.flush()
            db.add(
                Credential(
                    user_account_id=u.id,
                    credential_type="password",
                    password_hash=hash_password("OldStrong!123"),
                )
            )
            db.commit()
            user_id = u.id

        with TestClient(app) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "reset@example.com",
                    "password": "OldStrong!123",
                    "device_identifier": "d1",
                },
            )
            assert login.status_code == 200
            access = login.json()["access_token"]

            r1 = client.post("/api/v1/auth/forgot-password", json={"email": "ghost@example.com"})
            r2 = client.post("/api/v1/auth/forgot-password", json={"email": "reset@example.com"})
            assert r1.status_code == r2.status_code == 200
            assert r1.json() == r2.json()
            raw_token = _extract_token(mail.sent[0].body_text)

            # Reset password revokes existing session.
            done = client.post(
                "/api/v1/auth/reset-password",
                json={"token": raw_token, "new_password": "NewStrong!456"},
            )
            assert done.status_code == 200
            me_after = client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
            )
            assert me_after.status_code == 401
            old_login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "reset@example.com",
                    "password": "OldStrong!123",
                    "device_identifier": "d2",
                },
            )
            assert old_login.status_code == 401
            new_login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "reset@example.com",
                    "password": "NewStrong!456",
                    "device_identifier": "d2",
                },
            )
            assert new_login.status_code == 200

            # Expired token rejected.
            client.post("/api/v1/auth/forgot-password", json={"email": "reset@example.com"})
            tok2 = _extract_token(mail.sent[1].body_text)
            with sf() as db:
                row = db.execute(
                    select(AuthToken).where(AuthToken.token_hash == hash_one_time_token(tok2))
                ).scalar_one()
                row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
                db.commit()
            assert (
                client.post(
                    "/api/v1/auth/reset-password",
                    json={"token": tok2, "new_password": "AnotherStrong!789"},
                ).status_code
                == 401
            )

        with sf() as db:
            events = list(
                db.execute(
                    select(AuditEvent.action_code).where(AuditEvent.actor_user_id == user_id)
                )
                .scalars()
                .all()
            )
            assert "auth.password.reset_completed" in events
    finally:
        engine.dispose()


def test_change_password_revokes_other_sessions_and_login_lockout():
    app, sf, _mail, engine = _make_env(include_extensions=True, max_attempts=3)
    try:
        with sf() as db:
            u = UserAccount(
                email="lock@example.com", display_name="Lock", account_status="active"
            )
            db.add(u)
            db.flush()
            db.add(
                Credential(
                    user_account_id=u.id,
                    credential_type="password",
                    password_hash=hash_password("Initial!1234"),
                )
            )
            db.commit()

        with TestClient(app) as client:
            s1 = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "lock@example.com",
                    "password": "Initial!1234",
                    "device_identifier": "dev1",
                },
            ).json()
            s2 = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "lock@example.com",
                    "password": "Initial!1234",
                    "device_identifier": "dev2",
                },
            ).json()

            # Reject password reuse.
            assert (
                client.post(
                    "/api/v1/auth/change-password",
                    json={"current_password": "Initial!1234", "new_password": "Initial!1234"},
                    headers={"Authorization": f"Bearer {s1['access_token']}"},
                ).status_code
                == 400
            )

            ch = client.post(
                "/api/v1/auth/change-password",
                json={"current_password": "Initial!1234", "new_password": "Updated!5678"},
                headers={"Authorization": f"Bearer {s1['access_token']}"},
            )
            assert ch.status_code == 200
            # Caller session still valid; other session revoked.
            h1 = {"Authorization": f"Bearer {s1['access_token']}"}
            h2 = {"Authorization": f"Bearer {s2['access_token']}"}
            assert client.get("/api/v1/auth/me", headers=h1).status_code == 200
            assert client.get("/api/v1/auth/me", headers=h2).status_code == 401

            # Brute-force lockout after 3 wrong passwords returns generic 401 even for right pwd.
            for _ in range(3):
                r = client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": "lock@example.com",
                        "password": "WrongPassword!1",
                        "device_identifier": "dev3",
                    },
                )
                assert r.status_code == 401
                assert r.json()["error"]["code"] == "invalid_credentials"

            locked = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "lock@example.com",
                    "password": "Updated!5678",
                    "device_identifier": "dev3",
                },
            )
            assert locked.status_code == 401
            assert locked.json()["error"]["code"] == "invalid_credentials"

            # Password reset clears failed-login lockout without deleting login_attempt history.
            client.post("/api/v1/auth/forgot-password", json={"email": "lock@example.com"})
            reset_token = _extract_token(_mail.sent[-1].body_text)
            reset_resp = client.post(
                "/api/v1/auth/reset-password",
                json={"token": reset_token, "new_password": "PostReset!9999"},
            )
            assert reset_resp.status_code == 200
            recovered = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "lock@example.com",
                    "password": "PostReset!9999",
                    "device_identifier": "dev4",
                },
            )
            assert recovered.status_code == 200, recovered.text

        with sf() as db:
            from app.models import LoginAttempt

            ended = db.get(UserSession, s2["session_id"])
            assert ended is not None and ended.ended_at is not None
            failed_history = list(
                db.execute(
                    select(LoginAttempt).where(
                        LoginAttempt.success.is_(False),
                        LoginAttempt.failure_reason == "invalid_credentials",
                    )
                )
                .scalars()
                .all()
            )
            # Historical failed attempts remain intact for auditability.
            assert len(failed_history) == 3
            reset_audit = db.execute(
                select(AuditEvent).where(AuditEvent.action_code == "auth.password.reset_completed")
            ).scalar_one()
            assert reset_audit.after_data is not None
            assert reset_audit.after_data["lockout_cleared"] is True
    finally:
        engine.dispose()

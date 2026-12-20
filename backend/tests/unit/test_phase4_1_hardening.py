"""Phase 4.1 security hardening regression tests (no Neon required)."""

from __future__ import annotations

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool
from tests.unit.test_auth_phase3 import _build_sqlite_test_meta

from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.logging import REDACTED, redact_mapping
from app.core.passwords import hash_password
from app.core.permissions import PERM_MASTER_WRITE, PERM_USER_MANAGE
from app.database.mixins import install_immutability_guard
from app.database.session import DatabaseManager, get_db
from app.main import create_app
from app.models import (
    Credential,
    Permission,
    Role,
    RolePermission,
    UserAccount,
    UserRole,
)
from app.services.admin_service import list_users, soft_delete_user, update_user_status
from app.services.rbac_service import GLOBAL_USER_MANAGE_LOCK_KEY, acquire_global_admin_lock

TEST_JWT_SECRET = "h" * 64


# --- 1. Advisory lock ordering & no commit inside lock helper ---


def test_advisory_lock_runs_first_and_never_commits_on_postgresql():
    executed: list[tuple[str, dict[str, Any]]] = []
    committed = False

    class _FakePGDialect:
        name = "postgresql"

    class _FakeBind:
        dialect = _FakePGDialect()

    class _FakeResult:
        def scalar_one_or_none(self):
            return None

        def scalars(self):
            return self

        def all(self):
            return []

    class _FakePGSession:
        def get_bind(self):
            return _FakeBind()

        def execute(self, stmt, params=None):
            compiled = str(stmt.compile(dialect=postgresql.dialect()))
            executed.append((compiled, dict(params or {})))
            return _FakeResult()

        def commit(self):
            nonlocal committed
            committed = True

    fake_db = _FakePGSession()
    acquire_global_admin_lock(fake_db)  # type: ignore[arg-type]
    assert committed is False
    assert "pg_advisory_xact_lock" in executed[0][0]
    assert executed[0][1] == {"lock_key": GLOBAL_USER_MANAGE_LOCK_KEY}

    # Verify update_user_status acquires advisory lock BEFORE locking user_account FOR UPDATE.
    executed.clear()
    with pytest.raises(NotFoundError):
        update_user_status(
            fake_db,  # type: ignore[arg-type]
            999,
            account_status="suspended",
            actor_user_id=1,
        )
    assert "pg_advisory_xact_lock" in executed[0][0]
    assert "FROM identity.user_account" in executed[1][0]
    assert "FOR UPDATE" in executed[1][0]

    # Verify soft_delete_user uses the exact same canonical lock order.
    executed.clear()
    with pytest.raises(NotFoundError):
        soft_delete_user(fake_db, 999, actor_user_id=1)  # type: ignore[arg-type]
    assert "pg_advisory_xact_lock" in executed[0][0]
    assert "FROM identity.user_account" in executed[1][0]
    assert "FOR UPDATE" in executed[1][0]


# --- 2. Concurrent soft_delete + update_user_status consistency ---


def test_concurrent_soft_delete_and_status_update_never_leaves_active_deleted_user(
    tmp_path: Path,
):
    install_immutability_guard(Session)
    db_file = tmp_path / "admin_race.db"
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
    def _configure_sqlite(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    try:
        _build_sqlite_test_meta().create_all(engine)
        session_factory = sessionmaker(
            bind=engine,
            class_=Session,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
        with session_factory() as db:
            admin = UserAccount(
                email="adm@example.com",
                display_name="Admin",
                account_status="active",
            )
            target = UserAccount(
                email="usr@example.com",
                display_name="Target",
                account_status="suspended",
            )
            db.add_all([admin, target])
            db.flush()
            role = Role(code="adm_role", name="Admin")
            perm = Permission(code=PERM_USER_MANAGE)
            db.add_all([role, perm])
            db.flush()
            db.add(RolePermission(role_id=role.id, permission_id=perm.id))
            db.add(UserRole(user_account_id=admin.id, role_id=role.id, organisation_id=None))
            db.commit()
            admin_id, target_id = admin.id, target.id

        barrier = Barrier(2)

        def _run_delete() -> str:
            with session_factory() as db:
                barrier.wait(timeout=10)
                try:
                    soft_delete_user(db, target_id, actor_user_id=admin_id)
                    return "deleted"
                except ConflictError as exc:
                    db.rollback()
                    return f"conflict:{exc.code}"

        def _run_activate() -> str:
            with session_factory() as db:
                barrier.wait(timeout=10)
                try:
                    update_user_status(
                        db,
                        target_id,
                        account_status="active",
                        actor_user_id=admin_id,
                    )
                    return "activated"
                except ConflictError as exc:
                    db.rollback()
                    return f"conflict:{exc.code}"

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_del = pool.submit(_run_delete)
            f_act = pool.submit(_run_activate)
            res_del, res_act = f_del.result(), f_act.result()

        assert res_del == "deleted"
        assert res_act in ("activated", "conflict:account_deleted")

        # Regardless of winning order, target MUST NEVER be active AND soft-deleted.
        with session_factory() as db:
            final_user = db.get(UserAccount, target_id)
            assert final_user is not None
            assert final_user.deleted_at is not None
            assert final_user.account_status == "closed"
    finally:
        engine.dispose()
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{db_file}{suffix}")
            if p.exists():
                p.unlink()


# --- 3. Inactive master-data parent & language filtering ---


@pytest.fixture()
def master_filter_env():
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

    with session_factory() as db:
        admin = UserAccount(
            email="madmin@example.com",
            display_name="Master Admin",
            account_status="active",
        )
        db.add(admin)
        db.flush()
        db.add(
            Credential(
                user_account_id=admin.id,
                credential_type="password",
                password_hash=hash_password("MasterPass!2026"),
                created_by=admin.id,
            )
        )
        role = Role(code="master_admin", name="Master Admin")
        perm = Permission(code=PERM_MASTER_WRITE)
        db.add_all([role, perm])
        db.flush()
        db.add(RolePermission(role_id=role.id, permission_id=perm.id))
        db.add(UserRole(user_account_id=admin.id, role_id=role.id, organisation_id=None))
        db.commit()

    with TestClient(app, raise_server_exceptions=False) as client:
        tok = client.post(
            "/api/v1/auth/login",
            json={
                "email": "madmin@example.com",
                "password": "MasterPass!2026",
                "device_identifier": "mdev",
            },
        ).json()["access_token"]
        yield client, session_factory, {"Authorization": f"Bearer {tok}"}

    engine.dispose()


def test_inactive_languages_and_parents_are_filtered_from_public_queries(master_filter_env):
    client, _, admin_hdr = master_filter_env

    # Geography: India -> Karnataka -> Bengaluru.
    country = client.post(
        "/api/v1/admin/master-data/countries",
        json={"iso2": "IN", "name": "India"},
        headers=admin_hdr,
    ).json()
    state = client.post(
        "/api/v1/admin/master-data/states",
        json={"country_id": country["id"], "name": "Karnataka"},
        headers=admin_hdr,
    ).json()
    city = client.post(
        "/api/v1/admin/master-data/cities",
        json={"state_id": state["id"], "name": "Bengaluru"},
        headers=admin_hdr,
    ).json()

    # Deactivate country -> public state & city lists hide descendants; direct IDs stay accessible.
    assert (
        client.delete(
            f"/api/v1/admin/master-data/countries/{country['id']}",
            headers=admin_hdr,
        ).status_code
        == 200
    )
    assert client.get("/api/v1/master-data/states").json()["meta"]["total"] == 0
    assert client.get("/api/v1/master-data/cities").json()["meta"]["total"] == 0
    assert client.get(f"/api/v1/master-data/states/{state['id']}").status_code == 200
    assert client.get(f"/api/v1/master-data/cities/{city['id']}").status_code == 200

    # Job roles: one linked to active industry, one uncategorized (industry_id=None).
    ind = client.post(
        "/api/v1/admin/master-data/industries",
        json={"code": "IT", "name": "IT"},
        headers=admin_hdr,
    ).json()
    role_linked = client.post(
        "/api/v1/admin/master-data/job-roles",
        json={"code": "DEV", "name": "Developer", "industry_id": ind["id"]},
        headers=admin_hdr,
    ).json()
    client.post(
        "/api/v1/admin/master-data/job-roles",
        json={"code": "GEN", "name": "Generalist"},
        headers=admin_hdr,
    )
    assert client.get("/api/v1/master-data/job-roles").json()["meta"]["total"] == 2
    client.delete(f"/api/v1/admin/master-data/industries/{ind['id']}", headers=admin_hdr)
    remaining_roles = client.get("/api/v1/master-data/job-roles").json()
    assert remaining_roles["meta"]["total"] == 1
    assert remaining_roles["items"][0]["code"] == "GEN"
    assert client.get(f"/api/v1/master-data/job-roles/{role_linked['id']}").status_code == 200

    # Languages + localized lookups + UI translations.
    en = client.post(
        "/api/v1/admin/master-data/languages",
        json={"code": "en", "name": "English"},
        headers=admin_hdr,
    ).json()
    hi = client.post(
        "/api/v1/admin/master-data/languages",
        json={"code": "hi", "name": "Hindi"},
        headers=admin_hdr,
    ).json()
    lt = client.post(
        "/api/v1/admin/master-data/lookup-types",
        json={"code": "mode"},
        headers=admin_hdr,
    ).json()
    lv = client.post(
        "/api/v1/admin/master-data/lookup-values",
        json={"lookup_type_id": lt["id"], "code": "rem", "display_name": "Remote Base"},
        headers=admin_hdr,
    ).json()
    client.post(
        "/api/v1/admin/master-data/lookup-value-translations",
        json={"lookup_value_id": lv["id"], "language_id": en["id"], "display_name": "Remote EN"},
        headers=admin_hdr,
    )
    client.post(
        "/api/v1/admin/master-data/lookup-value-translations",
        json={"lookup_value_id": lv["id"], "language_id": hi["id"], "display_name": "रिमोट"},
        headers=admin_hdr,
    )
    client.post(
        "/api/v1/admin/master-data/ui-translations",
        json={"translation_key": "nav.home", "language_id": en["id"], "translated_text": "Home"},
        headers=admin_hdr,
    )
    client.post(
        "/api/v1/admin/master-data/ui-translations",
        json={"translation_key": "nav.home", "language_id": hi["id"], "translated_text": "होम"},
        headers=admin_hdr,
    )

    # Deactivate Hindi -> public queries fall back to EN and exclude HI translations.
    client.delete(f"/api/v1/admin/master-data/languages/{hi['id']}", headers=admin_hdr)

    localized = client.get("/api/v1/master-data/lookups/mode?lang=hi").json()
    assert localized[0]["display_name"] == "Remote EN"
    assert localized[0]["language_code"] == "en"

    assert client.get("/api/v1/master-data/translations/hi").json() == {"nav.home": "Home"}
    assert client.get("/api/v1/master-data/ui-translations").json()["meta"]["total"] == 1
    assert (
        client.get("/api/v1/master-data/ui-translations?include_inactive_languages=true")
        .status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/master-data/ui-translations?include_inactive_languages=true",
            headers=admin_hdr,
        ).json()["meta"]["total"]
        == 2
    )


# --- 4. Normalized compound / CamelCase / hyphenated / suffixed redaction ---


def test_audit_redaction_normalizes_camelcase_hyphens_suffixes_and_nested_lists():
    payload = {
        "newPassword": "secret-camel-password",
        "clientSecret": "secret-camel-client",
        "bearerToken": "secret-camel-token",
        "apiKey": "secret-camel-key",
        "x-api-key": "secret-hyphen-key",
        "client-secret": "secret-hyphen-client",
        "auth-token": "secret-hyphen-token",
        "password_value": "secret-pw-val",
        "secret_key": "secret-key-val",
        "token_value": "secret-tok-val",
        "api_key_hex": "secret-hex-val",
        "password_confirmation": "secret-confirm-val",
        "token_count": 12,
        "display_name": "Public Name",
        "nested_matrix": [[{"resetToken": "deep-secret", "label": "ok"}]],
    }
    cleaned = redact_mapping(payload)
    for k in (
        "newPassword",
        "clientSecret",
        "bearerToken",
        "apiKey",
        "x-api-key",
        "client-secret",
        "auth-token",
        "password_value",
        "secret_key",
        "token_value",
        "api_key_hex",
        "password_confirmation",
    ):
        assert cleaned[k] == REDACTED, f"{k} was not redacted"
    assert cleaned["token_count"] == 12
    assert cleaned["display_name"] == "Public Name"
    assert cleaned["nested_matrix"][0][0]["resetToken"] == REDACTED
    assert cleaned["nested_matrix"][0][0]["label"] == "ok"


# --- 6. Deterministic admin user pagination tie-breaker ---


def test_admin_list_users_uses_deterministic_id_tie_breaker(master_filter_env):
    _, session_factory, _ = master_filter_env
    with session_factory() as db:
        u1 = UserAccount(email="tie1@example.com", display_name="Tie 1", account_status="active")
        u2 = UserAccount(email="tie2@example.com", display_name="Tie 2", account_status="active")
        db.add_all([u1, u2])
        db.commit()
        users, total = list_users(db, sort_by="account_status", sort_dir="asc")
        assert total == 3
        ids = [u.id for u in users]
        assert ids == sorted(ids)

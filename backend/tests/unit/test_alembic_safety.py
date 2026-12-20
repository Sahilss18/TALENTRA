"""Mocked unit tests for all eight Phase 1.5 Alembic safety controls (no Neon required)."""

from __future__ import annotations

import logging
import runpy
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from alembic.operations import ops
from sqlalchemy import Column, Integer, MetaData, Table
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.database.alembic_safety import (
    build_alembic_connect_args,
    collect_secret_fragments,
    find_destructive_ops,
    guard_autogenerate_directives,
    include_name,
    include_object,
    resolve_alembic_url,
    sanitize_alembic_error,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
ALEMBIC_ENV_PATH = REPO_ROOT / "database" / "migrations" / "env.py"


def _make_settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


# --- 1. SSL mode forwarding ---


def test_build_alembic_connect_args_forwards_sslmode_for_psycopg():
    assert build_alembic_connect_args(
        "postgresql+psycopg://u:p@db.example/talentra",
        "require",
    ) == {"sslmode": "require"}
    assert build_alembic_connect_args("postgresql+psycopg://u:p@db.example/talentra", "") == {}
    assert build_alembic_connect_args("sqlite+pysqlite:///:memory:", "require") == {}


# --- 2 & 3. Direct vs pooled Neon URL warnings & accurate error ---


def test_resolve_alembic_url_prefers_direct_without_warning(caplog):
    cfg = _make_settings(
        database_url="postgresql+psycopg://u:p@ep-abc-pooler.neon.tech/db",
        direct_database_url="postgresql+psycopg://u:p@ep-abc.neon.tech/db",
    )
    with caplog.at_level(logging.WARNING, logger="talentra.alembic"):
        url = resolve_alembic_url(cfg)
    assert "ep-abc.neon.tech" in url
    assert caplog.records == []


def test_resolve_alembic_url_warns_on_fallback_and_pooler_without_leaking_url(caplog):
    secret_url = "postgresql+psycopg://neon_user:MySecretPw@ep-demo-pooler.neon.tech/talentra"
    cfg = _make_settings(database_url=secret_url, direct_database_url=None)
    with caplog.at_level(logging.WARNING, logger="talentra.alembic"):
        url = resolve_alembic_url(cfg)

    assert url == secret_url
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "falling back to DATABASE_URL" in messages
    assert "pooled endpoint (-pooler)" in messages
    assert "MySecretPw" not in messages
    assert "ep-demo-pooler.neon.tech" not in messages


def test_resolve_alembic_url_error_applies_to_online_and_offline():
    cfg = _make_settings(database_url=None, direct_database_url=None)
    with pytest.raises(RuntimeError, match="before running Alembic commands"):
        resolve_alembic_url(cfg)


# --- 5. Schema/view exclusion (including reflected objects) ---


def test_include_name_restricts_to_managed_schemas_and_excludes_alembic_version():
    assert include_name("identity", "schema", {}) is True
    assert include_name("public", "schema", {}) is False
    assert include_name("user_account", "table", {"schema_name": "identity"}) is True
    assert include_name("alembic_version", "table", {"schema_name": "identity"}) is False
    assert include_name("other", "table", {"schema_name": "public"}) is False


def test_include_object_excludes_model_and_reflected_views():
    meta = MetaData()
    model_view = Table(
        "wallet_balance",
        meta,
        Column("wallet_id", Integer),
        schema="billing",
        info={"is_view": True},
    )
    reflected_view = SimpleNamespace(schema="billing", info={})
    normal_table = SimpleNamespace(schema="identity", info={})

    assert include_object(model_view, "wallet_balance", "table", False, None) is False
    assert include_object(normal_table, "wallet_balance", "table", True, model_view) is False
    assert include_object(reflected_view, "wallet_balance", "table", True, None) is False
    assert include_object(normal_table, "alembic_version", "table", True, None) is False
    assert include_object(normal_table, "user_account", "table", True, None) is True


# --- 6. Autogenerate safety guards ---


def _autogen_ctx(enabled: bool = True) -> Any:
    return SimpleNamespace(config=SimpleNamespace(cmd_opts=SimpleNamespace(autogenerate=enabled)))


def test_guard_refuses_autogenerate_when_model_registry_is_empty():
    empty_meta = MetaData()
    with pytest.raises(RuntimeError, match="zero mapped tables"):
        guard_autogenerate_directives(
            _autogen_ctx(True),
            None,
            [],
            target_metadata=empty_meta,
        )


def test_guard_blocks_destructive_ops_unless_explicitly_allowed(caplog):
    partial_meta = MetaData()
    Table("user_account", partial_meta, Column("id", Integer, primary_key=True), schema="identity")

    upgrade_ops = ops.UpgradeOps(
        ops=[
            ops.DropTableOp("job_requirement", schema="jobs"),
            ops.ModifyTableOps(
                "user_account",
                ops=[ops.DropColumnOp("user_account", "legacy_col", schema="identity")],
                schema="identity",
            ),
        ]
    )
    directives = [SimpleNamespace(upgrade_ops=upgrade_ops)]

    found = find_destructive_ops(upgrade_ops)
    assert "DropTableOp(jobs.job_requirement)" in found
    assert "DropColumnOp(identity.user_account.legacy_col)" in found

    with (
        caplog.at_level(logging.WARNING, logger="talentra.alembic"),
        pytest.raises(RuntimeError, match="Refusing to autogenerate destructive migration"),
    ):
        guard_autogenerate_directives(
            _autogen_ctx(True),
            None,
            directives,
            target_metadata=partial_meta,
            allow_destructive=False,
        )
    assert any("partial model registry" in r.getMessage() for r in caplog.records)

    # Explicit opt-in permits generation.
    guard_autogenerate_directives(
        _autogen_ctx(True),
        None,
        directives,
        target_metadata=partial_meta,
        allow_destructive=True,
    )


def test_guard_ignores_non_autogenerate_runs():
    guard_autogenerate_directives(
        _autogen_ctx(False),
        None,
        [],
        target_metadata=MetaData(),
    )


# --- 7. Error sanitization ---


def test_sanitize_alembic_error_scrubs_secrets_and_query_params():
    url = "postgresql+psycopg://admin:P%40ss%2B1@ep-1.neon.tech/neondb?sslmode=require&token=tok99"
    fragments = collect_secret_fragments(url)
    exc = RuntimeError(f"failed connecting to {url} password=P%40ss%2B1")
    cleaned = sanitize_alembic_error(exc, fragments)
    assert "P%40ss%2B1" not in cleaned
    assert "ep-1.neon.tech" not in cleaned
    assert "tok99" not in cleaned
    assert "sslmode=require" not in cleaned
    assert "<REDACTED" in cleaned


# --- 2, 4, 7, 8. End-to-end mocked execution of database/migrations/env.py ---


def _run_env_py_mocked(
    monkeypatch,
    *,
    settings: Settings,
    connect_error: Exception | None = None,
) -> dict[str, Any]:
    captured: dict[str, Any] = {
        "file_config_kwargs": None,
        "create_engine_args": None,
        "create_engine_kwargs": None,
        "disposed": False,
        "configure_kwargs": None,
        "ran_migrations": False,
    }

    class _FakeTx:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeEngine:
        def connect(self):
            if connect_error is not None:
                raise connect_error
            return _FakeConn()

        def dispose(self):
            captured["disposed"] = True

    def _fake_create_engine(*args, **kwargs):
        captured["create_engine_args"] = args
        captured["create_engine_kwargs"] = kwargs
        return _FakeEngine()

    def _fake_file_config(_filename, **kwargs):
        captured["file_config_kwargs"] = kwargs

    fake_file_cfg = SimpleNamespace(get=lambda *_args, **_kwargs: "")
    fake_config = SimpleNamespace(
        config_file_name="alembic.ini",
        config_ini_section="alembic",
        file_config=fake_file_cfg,
        cmd_opts=SimpleNamespace(autogenerate=False),
        get_main_option=lambda *_args, **_kwargs: "",
    )

    fake_alembic = types.ModuleType("alembic")
    fake_context = SimpleNamespace(
        config=fake_config,
        is_offline_mode=lambda: False,
        configure=lambda **kwargs: captured.update({"configure_kwargs": kwargs}),
        begin_transaction=lambda: _FakeTx(),
        run_migrations=lambda: captured.update({"ran_migrations": True}),
    )
    fake_alembic.context = fake_context  # type: ignore[attr-defined]

    import logging.config as logging_config

    import sqlalchemy

    monkeypatch.setitem(sys.modules, "alembic", fake_alembic)
    monkeypatch.setattr(logging_config, "fileConfig", _fake_file_config)
    monkeypatch.setattr(sqlalchemy, "create_engine", _fake_create_engine)
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)

    runpy.run_path(str(ALEMBIC_ENV_PATH), run_name="__main__")
    return captured


def test_env_py_preserves_loggers_forwards_ssl_handles_percent_password_and_disposes(monkeypatch):
    # Password has %2B/%40 (URL-encoded +/@) which would break configparser interpolation.
    direct_url = "postgresql+psycopg://neon:p%40ss%2Bword@ep-direct.neon.tech/talentra"
    cfg = _make_settings(direct_database_url=direct_url, db_ssl_mode="require")

    captured = _run_env_py_mocked(monkeypatch, settings=cfg)

    assert captured["file_config_kwargs"] == {"disable_existing_loggers": False}
    assert captured["create_engine_args"] == (direct_url,)
    assert captured["create_engine_kwargs"]["connect_args"] == {"sslmode": "require"}
    assert captured["ran_migrations"] is True
    assert captured["disposed"] is True
    assert callable(captured["configure_kwargs"]["process_revision_directives"])


def test_env_py_sanitizes_connection_errors_and_still_disposes(monkeypatch):
    secret_url = "postgresql+psycopg://alice:SuperSecret%401@ep-s.neon.tech/db?sslmode=require"
    cfg = _make_settings(direct_database_url=secret_url, db_ssl_mode="require")

    with pytest.raises(RuntimeError) as exc_info:
        _run_env_py_mocked(
            monkeypatch,
            settings=cfg,
            connect_error=OperationalError(
                "connect",
                {},
                Exception(f"cannot reach {secret_url}"),
            ),
        )

    msg = str(exc_info.value)
    assert "SuperSecret%401" not in msg
    assert "ep-s.neon.tech" not in msg
    assert "alice" not in msg
    assert exc_info.value.__cause__ is None

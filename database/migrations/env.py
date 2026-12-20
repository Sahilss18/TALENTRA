"""Alembic migration environment for Talentra (multi-schema, Neon-safe)."""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path
from typing import Any

from alembic import context
from sqlalchemy import Engine, create_engine, pool

# Ensure backend/ is importable regardless of current working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.database.alembic_safety import (  # noqa: E402
    build_alembic_connect_args,
    collect_secret_fragments,
    guard_autogenerate_directives,
    include_name,
    include_object,
    resolve_alembic_url,
    sanitize_alembic_error,
)
from app.models import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _process_revision_directives(migration_context: Any, revision: Any, directives: list[Any]):
    guard_autogenerate_directives(
        migration_context,
        revision,
        directives,
        target_metadata=target_metadata,
    )


def _read_ini_url_raw() -> str | None:
    """Read sqlalchemy.url from alembic config without configparser % interpolation."""
    file_cfg = getattr(config, "file_config", None)
    if file_cfg is not None:
        raw = file_cfg.get(config.config_ini_section, "sqlalchemy.url", fallback="", raw=True)
        return raw.strip() or None
    return (config.get_main_option("sqlalchemy.url") or "").strip() or None


def _resolve_url_and_secrets() -> tuple[str, list[str]]:
    settings = get_settings()
    cli_url = _read_ini_url_raw()
    url = cli_url if cli_url else resolve_alembic_url(settings)
    secret_values = collect_secret_fragments(
        url,
        settings.normalized_database_url(direct=False),
        settings.normalized_database_url(direct=True),
    )
    return url, secret_values


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (SQL generation without connecting)."""
    url, secret_values = _resolve_url_and_secrets()
    try:
        context.configure(
            url=url,
            target_metadata=target_metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
            include_schemas=True,
            include_name=include_name,
            include_object=include_object,
            process_revision_directives=_process_revision_directives,
            compare_type=True,
            compare_server_default=True,
            version_table_schema="public",
        )
        with context.begin_transaction():
            context.run_migrations()
    except Exception as exc:  # noqa: BLE001
        sanitized = sanitize_alembic_error(exc, secret_values)
        raise RuntimeError(
            f"Alembic offline run failed ({type(exc).__name__}): {sanitized}"
        ) from None


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using create_engine directly (no % interpolation)."""
    settings = get_settings()
    url, secret_values = _resolve_url_and_secrets()
    connect_args = build_alembic_connect_args(url, settings.db_ssl_mode)
    connectable: Engine | None = None

    try:
        connectable = create_engine(
            url,
            poolclass=pool.NullPool,
            connect_args=connect_args,
            future=True,
        )
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                include_schemas=True,
                include_name=include_name,
                include_object=include_object,
                process_revision_directives=_process_revision_directives,
                compare_type=True,
                compare_server_default=True,
                version_table_schema="public",
            )
            with context.begin_transaction():
                context.run_migrations()
    except Exception as exc:  # noqa: BLE001
        sanitized = sanitize_alembic_error(exc, secret_values)
        raise RuntimeError(
            f"Alembic online run failed ({type(exc).__name__}): {sanitized}"
        ) from None
    finally:
        if connectable is not None:
            connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

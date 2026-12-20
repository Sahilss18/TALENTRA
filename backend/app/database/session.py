"""Synchronous SQLAlchemy 2.0 engine, session factory, and readiness checks."""

from __future__ import annotations

import logging
import time
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceUnavailableError
from app.database.mixins import install_immutability_guard

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DatabaseHealth:
    """Result of a read-only database connectivity check."""

    ok: bool
    latency_ms: float | None = None
    error: str | None = None


class DatabaseManager:
    """Owns the SQLAlchemy Engine and sessionmaker for the app lifecycle."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None
        install_immutability_guard(Session)

    @property
    def is_configured(self) -> bool:
        return self._settings.normalized_database_url() is not None

    def _build_connect_args(self, url: str) -> dict[str, Any]:
        args: dict[str, Any] = {}
        if url.startswith("postgresql+psycopg://"):
            if self._settings.db_ssl_mode:
                args["sslmode"] = self._settings.db_ssl_mode
            if self._settings.db_use_pgbouncer_transaction_mode:
                # Disable server-side prepared statements for PgBouncer transaction pooling.
                args["prepare_threshold"] = None
        return args

    def get_engine(self) -> Engine:
        if self._engine is None:
            url = self._settings.normalized_database_url()
            if not url:
                raise ServiceUnavailableError(
                    "Database is not configured",
                    code="database_not_configured",
                )
            engine_kwargs: dict[str, Any] = {
                "echo": self._settings.db_echo,
                "pool_pre_ping": self._settings.db_pool_pre_ping,
                "connect_args": self._build_connect_args(url),
                "future": True,
            }
            if not url.startswith("sqlite"):
                engine_kwargs.update(
                    {
                        "pool_size": self._settings.db_pool_size,
                        "max_overflow": self._settings.db_max_overflow,
                        "pool_recycle": self._settings.db_pool_recycle_seconds,
                        "pool_timeout": self._settings.db_pool_timeout_seconds,
                    }
                )
            self._engine = create_engine(url, **engine_kwargs)
        return self._engine

    def get_session_factory(self) -> sessionmaker[Session]:
        if self._session_factory is None:
            self._session_factory = sessionmaker(
                bind=self.get_engine(),
                class_=Session,
                autocommit=False,
                autoflush=False,
                expire_on_commit=False,
            )
        return self._session_factory

    def create_session(self) -> Session:
        return self.get_session_factory()()

    def check_readiness(self) -> DatabaseHealth:
        """Run a strictly read-only SELECT 1 probe without leaking secrets."""
        if not self.is_configured:
            return DatabaseHealth(ok=False, error="DATABASE_URL is not configured")
        start = time.perf_counter()
        try:
            with self.get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return DatabaseHealth(ok=True, latency_ms=latency_ms)
        except SQLAlchemyError as exc:
            logger.warning("Database readiness check failed: %s", type(exc).__name__)
            return DatabaseHealth(ok=False, error=type(exc).__name__)
        except Exception as exc:  # pragma: no cover - defensive fallback
            logger.warning("Unexpected readiness error: %s", type(exc).__name__)
            return DatabaseHealth(ok=False, error=type(exc).__name__)

    def dispose(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None


_default_manager: DatabaseManager | None = None


def get_db_manager() -> DatabaseManager:
    """Return process-wide DatabaseManager bound to cached settings."""
    global _default_manager
    if _default_manager is None:
        _default_manager = DatabaseManager(get_settings())
    return _default_manager


def reset_db_manager() -> None:
    """Dispose and clear cached DatabaseManager (used in tests)."""
    global _default_manager
    if _default_manager is not None:
        _default_manager.dispose()
        _default_manager = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a synchronous SQLAlchemy Session per request."""
    session = get_db_manager().create_session()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

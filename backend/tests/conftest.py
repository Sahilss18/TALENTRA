"""Shared pytest fixtures for Phase 1 unit tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.database.session import DatabaseManager, reset_db_manager
from app.main import create_app


@pytest.fixture(autouse=True)
def _reset_caches():
    get_settings.cache_clear()
    reset_db_manager()
    yield
    get_settings.cache_clear()
    reset_db_manager()


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        debug=False,
        log_format="json",
        database_url=None,
    )


@pytest.fixture()
def make_client():
    """Factory creating a TestClient with isolated Settings and DatabaseManager."""

    def _factory(settings: Settings) -> TestClient:
        manager = DatabaseManager(settings)
        app = create_app(settings=settings, db_manager=manager)
        return TestClient(app, raise_server_exceptions=False)

    return _factory

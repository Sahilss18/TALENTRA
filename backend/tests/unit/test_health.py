"""Tests for FastAPI startup, liveness, and readiness endpoints."""

from __future__ import annotations

from app.core.config import Settings


def test_liveness_returns_ok_without_db(make_client, test_settings):
    with make_client(test_settings) as client:
        resp = client.get("/api/v1/health/live")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"
    assert "X-Request-ID" in resp.headers


def test_readiness_returns_503_when_database_unconfigured(make_client, test_settings):
    with make_client(test_settings) as client:
        resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"]["status"] == "error"


def test_readiness_returns_200_with_sqlite_in_memory(make_client):
    cfg = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url="sqlite+pysqlite:///:memory:",
    )
    with make_client(cfg) as client:
        resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["database"]["latency_ms"] is not None


def test_production_hides_openapi_docs(make_client):
    cfg = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="production",
        database_url="postgresql+psycopg://u:p@db.example/talentra",
        jwt_secret="x" * 48,
    )
    with make_client(cfg) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404

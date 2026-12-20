"""Tests for correlation middleware, security headers, error envelopes, and redaction."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.exceptions import ForbiddenError
from app.core.logging import REDACTED, redact_mapping
from app.database.session import DatabaseManager
from app.main import create_app


def test_correlation_id_passthrough_and_sanitization(make_client, test_settings):
    with make_client(test_settings) as client:
        resp = client.get("/api/v1/health/live", headers={"X-Request-ID": "req-123_abc"})
        assert resp.headers["X-Request-ID"] == "req-123_abc"
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"

        bad = client.get("/api/v1/health/live", headers={"X-Request-ID": "bad\nheader"})
        assert bad.headers["X-Request-ID"] != "bad\nheader"
        assert len(bad.headers["X-Request-ID"]) == 36


def test_http_404_uses_standard_error_envelope(make_client, test_settings):
    with make_client(test_settings) as client:
        resp = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "cid-404"})
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "http_404"
    assert body["error"]["correlation_id"] == "cid-404"


def test_domain_and_unhandled_exceptions_use_envelope(test_settings):
    app = create_app(settings=test_settings, db_manager=DatabaseManager(test_settings))

    @app.get("/_test/forbidden")
    def _forbidden():
        raise ForbiddenError("Access denied")

    @app.get("/_test/boom")
    def _boom():
        raise RuntimeError("sensitive internal detail password=123")

    with TestClient(app, raise_server_exceptions=False) as client:
        r1 = client.get("/_test/forbidden")
        assert r1.status_code == 403
        assert r1.json()["error"]["code"] == "forbidden"

        r2 = client.get("/_test/boom")
        assert r2.status_code == 500
        assert r2.json()["error"]["code"] == "internal_error"
        assert "password=123" not in r2.text


def test_log_redaction_masks_nested_secrets():
    payload = {
        "email": "user@example.com",
        "password": "secret",
        "nested": {"access_token": "jwt", "database_url": "postgresql://..."},
        "items": [{"refresh_token_hash": "abc"}],
    }
    redacted = redact_mapping(payload)
    assert redacted["email"] == "user@example.com"
    assert redacted["password"] == REDACTED
    assert redacted["nested"]["access_token"] == REDACTED
    assert redacted["nested"]["database_url"] == REDACTED
    assert redacted["items"][0]["refresh_token_hash"] == REDACTED

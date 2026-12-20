"""Tests for typed configuration loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, ENV_FILE_PATH, Settings


def test_default_settings_load_without_env_file():
    cfg = Settings(_env_file=None)  # type: ignore[call-arg]
    assert cfg.app_name == "Talentra API"
    assert cfg.app_env == "development"
    assert cfg.api_v1_prefix == "/api/v1"
    assert cfg.normalized_database_url() is None


def test_database_url_scheme_normalization_and_secret_masking():
    cfg = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgres://alice:supersecret@db.example/talentra",
    )
    assert cfg.normalized_database_url() == "postgresql+psycopg://alice:supersecret@db.example/talentra"
    assert cfg.normalized_database_url(direct=True) == cfg.normalized_database_url()
    assert "supersecret" not in repr(cfg)


def test_direct_database_url_takes_precedence_for_migrations():
    cfg = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgresql+psycopg://u:p@pool.example/talentra",
        direct_database_url="postgresql+psycopg://u:p@direct.example/talentra",
    )
    assert "pool.example" in (cfg.normalized_database_url(direct=False) or "")
    assert "direct.example" in (cfg.normalized_database_url(direct=True) or "")


def test_invalid_database_scheme_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="mysql://u:p@localhost/db")  # type: ignore[call-arg]


def test_cors_origins_parses_comma_separated_and_json():
    cfg_csv = Settings(
        _env_file=None,  # type: ignore[call-arg]
        cors_origins="http://a.test, http://b.test",  # type: ignore[arg-type]
    )
    assert cfg_csv.cors_origins == ["http://a.test", "http://b.test"]

    cfg_json = Settings(
        _env_file=None,  # type: ignore[call-arg]
        cors_origins='["http://x.test"]',  # type: ignore[arg-type]
    )
    assert cfg_json.cors_origins == ["http://x.test"]


def test_production_requires_database_url_strong_jwt_and_no_debug():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", debug=True)  # type: ignore[call-arg]

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            app_env="production",
            database_url="postgresql+psycopg://u:p@db.example/talentra",
            jwt_secret="too-short",
        )

    valid = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="production",
        database_url="postgresql+psycopg://u:p@db.example/talentra",
        jwt_secret="a" * 40,
    )
    assert valid.app_env == "production"


def test_env_file_path_resolves_to_backend_dotenv_regardless_of_cwd(tmp_path: Path, monkeypatch):
    assert ENV_FILE_PATH == BACKEND_DIR / ".env"
    assert ENV_FILE_PATH.name == ".env"
    assert ENV_FILE_PATH.parent.name == "backend"
    assert Settings.model_config.get("env_file") == ENV_FILE_PATH

    # Verify loading from an explicit backend-style .env works from another CWD.
    fake_backend = tmp_path / "backend"
    fake_backend.mkdir()
    fake_env = fake_backend / ".env"
    fake_env.write_text("APP_NAME=Talentra CWD Test\nLOG_FORMAT=text\n", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    cfg = Settings(_env_file=fake_env)  # type: ignore[call-arg]
    assert cfg.app_name == "Talentra CWD Test"
    assert cfg.log_format == "text"

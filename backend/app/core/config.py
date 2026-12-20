"""Typed application configuration using pydantic-settings."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = BACKEND_DIR / ".env"

AppEnv = Literal["development", "staging", "production", "test"]
LogFormat = Literal["json", "text"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_INSECURE_JWT_PLACEHOLDERS = {
    "",
    "replace-with-at-least-32-random-bytes",
    "replace_with_a_long_random_secret",
    "changeme",
    "secret",
}


class Settings(BaseSettings):
    """Centralized, validated runtime settings.

    Secrets are wrapped in SecretStr so they are masked in logs and repr output.
    """

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Talentra API"
    app_version: str = "0.1.0"
    app_env: AppEnv = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: LogLevel = "INFO"
    log_format: LogFormat = "json"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"]
    )

    # Database (sync SQLAlchemy 2.0 + Psycopg 3)
    database_url: SecretStr | None = None
    direct_database_url: SecretStr | None = None
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_pool_recycle_seconds: int = Field(default=300, ge=30, le=3600)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=120)
    db_pool_pre_ping: bool = True
    db_echo: bool = False
    db_ssl_mode: str | None = None
    db_use_pgbouncer_transaction_mode: bool = False

    # Security placeholders (enforced starting Phase 3; strict in staging/prod)
    jwt_secret: SecretStr | None = None
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    field_encryption_key: SecretStr | None = None
    lookup_hash_key: SecretStr | None = None

    # Account lifecycle & brute-force lockout controls
    auth_lockout_enabled: bool = True
    auth_lockout_max_attempts: int = Field(default=5, ge=1, le=50)
    auth_lockout_window_minutes: int = Field(default=15, ge=1, le=1440)
    email_verification_expire_hours: int = Field(default=24, ge=1, le=168)
    password_reset_expire_minutes: int = Field(default=30, ge=5, le=240)
    invitation_expire_hours: int = Field(default=72, ge=1, le=720)

    # Optional external services
    redis_url: SecretStr | None = None
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.1:8b"
    ollama_embedding_model: str = "embeddinggemma"
    cloud_ai_provider: str = "disabled"
    cloud_ai_api_key: SecretStr | None = None

    @field_validator("api_v1_prefix")
    @classmethod
    def _normalize_prefix(cls, value: str) -> str:
        prefix = value.strip()
        if not prefix.startswith("/"):
            prefix = f"/{prefix}"
        return prefix.rstrip("/") or "/api/v1"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of strings")
                return [str(origin).strip() for origin in parsed if str(origin).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @field_validator("database_url", "direct_database_url", mode="before")
    @classmethod
    def _empty_url_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("database_url", "direct_database_url")
    @classmethod
    def _validate_psycopg_scheme(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value()
        allowed_prefixes = (
            "postgresql+psycopg://",
            "postgresql://",
            "postgres://",
            "sqlite://",
            "sqlite+pysqlite://",
        )
        if not raw.startswith(allowed_prefixes):
            raise ValueError(
                "Database URL must use postgresql+psycopg:// (or postgresql:// / postgres://)"
            )
        return value

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> Settings:
        if self.app_env in {"staging", "production"}:
            if self.debug:
                raise ValueError("DEBUG must be false in staging/production")
            if self.database_url is None:
                raise ValueError("DATABASE_URL is required in staging/production")
            jwt_val = self.jwt_secret.get_secret_value().strip() if self.jwt_secret else ""
            if jwt_val in _INSECURE_JWT_PLACEHOLDERS or len(jwt_val) < 32:
                raise ValueError(
                    "JWT_SECRET must be set to a strong secret (>=32 chars) in staging/production"
                )
        return self

    def normalized_database_url(self, *, direct: bool = False) -> str | None:
        """Return normalized SQLAlchemy URL string without logging or exposing it."""
        secret = (self.direct_database_url or self.database_url) if direct else self.database_url
        if secret is None:
            return None
        raw = secret.get_secret_value()
        if raw.startswith("postgres://"):
            return "postgresql+psycopg://" + raw[len("postgres://") :]
        if raw.startswith("postgresql://"):
            return "postgresql+psycopg://" + raw[len("postgresql://") :]
        return raw


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance. Call get_settings.cache_clear() in tests."""
    return Settings()

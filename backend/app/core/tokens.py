"""JWT access-token and opaque refresh-token cryptographic utilities."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from jwt import InvalidTokenError

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError, UnauthorizedError

ACCESS_TOKEN_TYPE = "access"
MIN_SECRET_LENGTH = 32

_DISALLOWED_SECRETS = frozenset(
    {
        "",
        "replace-with-at-least-32-random-bytes",
        "replace_with_a_long_random_secret",
        "changeme",
        "secret",
    }
)


@dataclass(frozen=True)
class AccessTokenClaims:
    """Validated claims extracted from a JWT access token."""

    user_id: int
    session_id: int
    jti: str
    issued_at: datetime
    expires_at: datetime
    org_id: int | None = None


def _get_signing_secret(settings: Settings) -> str:
    """Return validated JWT signing secret; never uses a hardcoded fallback."""
    secret = settings.jwt_secret.get_secret_value().strip() if settings.jwt_secret else ""
    if secret in _DISALLOWED_SECRETS or len(secret) < MIN_SECRET_LENGTH:
        raise ServiceUnavailableError(
            "JWT signing secret is not properly configured",
            code="jwt_not_configured",
        )
    return secret


def create_access_token(
    *,
    user_id: int,
    session_id: int,
    settings: Settings,
    org_id: int | None = None,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Mint a short-lived signed JWT access token without PII claims.

    Returns (encoded_token, expires_in_seconds).
    """
    secret = _get_signing_secret(settings)
    issued = now or datetime.now(UTC)
    expires_in = settings.access_token_expire_minutes * 60
    expires = issued + timedelta(seconds=expires_in)

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "sid": session_id,
        "jti": uuid4().hex,
        "typ": ACCESS_TOKEN_TYPE,
        "iat": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
    }
    if org_id is not None:
        payload["org_id"] = org_id

    token = jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Verify signature, algorithm, expiration, required claims, and token type."""
    secret = _get_signing_secret(settings)
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "sid", "jti", "iat", "exp", "typ"]},
        )
    except InvalidTokenError:
        raise UnauthorizedError("Invalid or expired access token", code="invalid_token") from None

    if payload.get("typ") != ACCESS_TOKEN_TYPE:
        raise UnauthorizedError("Invalid token type", code="invalid_token_type")

    try:
        user_id = int(payload["sub"])
        session_id = int(payload["sid"])
        jti = str(payload["jti"])
        iat = datetime.fromtimestamp(int(payload["iat"]), tz=UTC)
        exp = datetime.fromtimestamp(int(payload["exp"]), tz=UTC)
        raw_org_id = payload.get("org_id")
        org_id = int(raw_org_id) if raw_org_id is not None else None
    except (KeyError, TypeError, ValueError):
        raise UnauthorizedError("Malformed access token claims", code="invalid_token") from None

    if user_id <= 0 or session_id <= 0 or not jti:
        raise UnauthorizedError("Malformed access token claims", code="invalid_token")

    return AccessTokenClaims(
        user_id=user_id,
        session_id=session_id,
        jti=jti,
        issued_at=iat,
        expires_at=exp,
        org_id=org_id,
    )


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest of a raw opaque refresh token for DB storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_refresh_token_hash(raw_token: str, stored_hash: str) -> bool:
    """Constant-time verification of a raw refresh token against its stored hash."""
    computed = hash_refresh_token(raw_token)
    return hmac.compare_digest(computed, stored_hash)

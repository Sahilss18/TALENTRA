"""Unit tests for Argon2id passwords, JWT access tokens, and opaque refresh tokens."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError, UnauthorizedError
from app.core.passwords import (
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_dummy_password,
    verify_password,
)
from app.core.tokens import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_refresh_token_hash,
)

TEST_SECRET = "t" * 64


def _settings(**overrides) -> Settings:
    values = {"app_env": "test", "jwt_secret": TEST_SECRET}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def test_argon2id_hash_and_verify():
    hashed = hash_password("StrongPass!2026")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPass!2026", hashed) is True
    assert verify_password("WrongPass!2026", hashed) is False
    assert verify_password("anything", "not-a-valid-hash") is False
    assert needs_rehash(hashed) is False
    verify_dummy_password("probe-password")


@pytest.mark.parametrize("bad_password", ["", "short", "        ", "a" * 129])
def test_password_strength_rejects_weak_inputs(bad_password: str):
    with pytest.raises(ValueError):
        validate_password_strength(bad_password)


def test_access_token_roundtrip_and_no_pii():
    cfg = _settings(access_token_expire_minutes=15)
    now = datetime.now(UTC)
    token, expires_in = create_access_token(
        user_id=42,
        session_id=7,
        org_id=9,
        settings=cfg,
        now=now,
    )
    assert expires_in == 900

    claims = decode_access_token(token, cfg)
    assert claims.user_id == 42
    assert claims.session_id == 7
    assert claims.org_id == 9
    assert claims.jti

    raw_payload = jwt.decode(token, options={"verify_signature": False})
    assert "email" not in raw_payload
    assert "phone" not in raw_payload
    assert "password" not in raw_payload
    assert raw_payload["typ"] == "access"


def test_access_token_rejects_expired_wrong_secret_wrong_type_and_bad_alg():
    cfg = _settings(access_token_expire_minutes=1)
    past = datetime.now(UTC) - timedelta(minutes=10)
    expired, _ = create_access_token(user_id=1, session_id=1, settings=cfg, now=past)
    with pytest.raises(UnauthorizedError):
        decode_access_token(expired, cfg)

    valid, _ = create_access_token(user_id=1, session_id=1, settings=cfg)
    other_cfg = _settings(jwt_secret="z" * 48)
    with pytest.raises(UnauthorizedError):
        decode_access_token(valid, other_cfg)

    wrong_type = jwt.encode(
        {
            "sub": "1",
            "sid": 1,
            "jti": "abc",
            "typ": "refresh",
            "iat": int(datetime.now(UTC).timestamp()),
            "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
        },
        TEST_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(UnauthorizedError, match="token type"):
        decode_access_token(wrong_type, cfg)

    # Algorithm mismatch (HS512 token decoded by HS256 verifier).
    wrong_alg = jwt.encode(
        {
            "sub": "1",
            "sid": 1,
            "jti": "abc",
            "typ": "access",
            "iat": int(datetime.now(UTC).timestamp()),
            "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
        },
        TEST_SECRET,
        algorithm="HS512",
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(wrong_alg, cfg)


def test_missing_or_weak_jwt_secret_fails_closed():
    weak_cfg = _settings(jwt_secret="short")
    with pytest.raises(ServiceUnavailableError):
        create_access_token(user_id=1, session_id=1, settings=weak_cfg)

    empty_cfg = _settings(jwt_secret=None)
    with pytest.raises(ServiceUnavailableError):
        decode_access_token("a.b.c", empty_cfg)


def test_opaque_refresh_token_hash_and_constant_time_verify():
    raw = generate_refresh_token()
    assert len(raw) >= 48
    digest = hash_refresh_token(raw)
    assert digest != raw
    assert len(digest) == 64
    assert verify_refresh_token_hash(raw, digest) is True
    assert verify_refresh_token_hash(raw + "tampered", digest) is False

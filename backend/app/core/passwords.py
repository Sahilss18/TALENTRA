"""Argon2id password hashing, verification, and strength checks."""

from __future__ import annotations

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

_HASHER = PasswordHasher(type=Type.ID)

# Computed once per process to equalize Argon2id work when login email does not exist.
_DUMMY_HASH = _HASHER.hash("talentra-timing-equalization-dummy-secret-value")


def validate_password_strength(password: str) -> str:
    """Validate baseline password rules without logging or echoing the password."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_LENGTH} characters long")
    if not password.strip():
        raise ValueError("Password cannot be blank or whitespace only")
    return password


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _HASHER.hash(plain_password)


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return bool(_HASHER.verify(stored_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run Argon2id verification against a dummy hash to reduce timing enumeration."""
    verify_password(plain_password, _DUMMY_HASH)


def needs_rehash(stored_hash: str) -> bool:
    """Return True if stored hash parameters should be upgraded."""
    try:
        return bool(_HASHER.check_needs_rehash(stored_hash))
    except InvalidHashError:
        return False

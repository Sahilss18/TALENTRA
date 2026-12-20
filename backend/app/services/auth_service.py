"""Authentication workflows: registration, login, token refresh, and logout."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    UnauthorizedError,
)
from app.core.passwords import (
    hash_password,
    needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.core.tokens import create_access_token
from app.models.identity import Credential, UserAccount
from app.models.master import Language
from app.schemas.auth import (
    AuthPrincipal,
    LoginRequest,
    RegisterRequest,
    TokenPairResponse,
)
from app.services.licensing_service import (
    enforce_device_capacity,
    ensure_device_allowed_and_register,
    record_login_attempt,
)
from app.services.rbac_service import has_org_role_assignment
from app.services.session_service import (
    create_session,
    get_active_session_by_id,
    revoke_session,
    rotate_refresh_token,
)


def _generic_login_error() -> UnauthorizedError:
    return UnauthorizedError("Invalid email or password", code="invalid_credentials")


def register_user(db: Session, payload: RegisterRequest) -> UserAccount:
    """Register a new user account and Argon2id password credential.

    Respects existing schema default `account_status='pending'` and does not
    invent unseeded role assignments or email-verification tables.
    """
    existing = db.execute(
        select(UserAccount.id).where(UserAccount.email == payload.email)
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("An account with this email already exists", code="email_exists")

    if payload.preferred_language_id is not None:
        lang_exists = db.execute(
            select(Language.id).where(Language.id == payload.preferred_language_id)
        ).scalar_one_or_none()
        if lang_exists is None:
            raise BadRequestError(
                "Invalid preferred_language_id",
                code="invalid_language",
            )

    user = UserAccount(
        email=payload.email,
        display_name=payload.display_name,
        phone_e164=payload.phone_e164,
        phone_country_code=payload.phone_country_code,
        preferred_language_id=payload.preferred_language_id,
        account_status="pending",
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError(
            "An account with this email already exists", code="email_exists"
        ) from None

    credential = Credential(
        user_account_id=user.id,
        credential_type="password",
        password_hash=hash_password(payload.password),
        password_changed_at=datetime.now(UTC),
        created_by=user.id,
    )
    db.add(credential)
    db.commit()
    db.refresh(user)
    return user


def login_user(
    db: Session,
    payload: LoginRequest,
    *,
    settings: Settings,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> TokenPairResponse:
    """Authenticate a user, enforce device limits, register device, and issue tokens."""
    now = datetime.now(UTC)
    user = db.execute(
        select(UserAccount).where(UserAccount.email == payload.email)
    ).scalar_one_or_none()

    if user is None:
        verify_dummy_password(payload.password)
        record_login_attempt(
            db,
            user_account_id=None,
            device_identifier=payload.device_identifier,
            success=False,
            failure_reason="invalid_credentials",
            ip_address=ip_address,
        )
        db.commit()
        raise _generic_login_error()

    credential = db.execute(
        select(Credential).where(
            Credential.user_account_id == user.id,
            Credential.credential_type == "password",
        )
    ).scalar_one_or_none()

    if credential is None:
        verify_dummy_password(payload.password)
        record_login_attempt(
            db,
            user_account_id=user.id,
            device_identifier=payload.device_identifier,
            success=False,
            failure_reason="invalid_credentials",
            ip_address=ip_address,
        )
        db.commit()
        raise _generic_login_error()

    if not verify_password(payload.password, credential.password_hash):
        record_login_attempt(
            db,
            user_account_id=user.id,
            device_identifier=payload.device_identifier,
            success=False,
            failure_reason="invalid_credentials",
            ip_address=ip_address,
        )
        db.commit()
        raise _generic_login_error()

    if user.deleted_at is not None or user.account_status != "active":
        reason = (
            "account_deleted"
            if user.deleted_at is not None
            else f"status_{user.account_status}"
        )
        record_login_attempt(
            db,
            user_account_id=user.id,
            device_identifier=payload.device_identifier,
            success=False,
            failure_reason=reason,
            ip_address=ip_address,
        )
        db.commit()
        raise _generic_login_error()

    if payload.organisation_id is not None and not has_org_role_assignment(
        db, user.id, payload.organisation_id
    ):
        record_login_attempt(
            db,
            user_account_id=user.id,
            device_identifier=payload.device_identifier,
            success=False,
            failure_reason="org_access_denied",
            ip_address=ip_address,
        )
        db.commit()
        raise ForbiddenError(
            "User is not assigned to the requested organisation",
            code="org_access_denied",
        )

    try:
        enforce_device_capacity(db, user.id, payload.device_identifier, now=now)
        ensure_device_allowed_and_register(
            db,
            user.id,
            payload.device_identifier,
            payload.device_name,
        )
    except ForbiddenError as exc:
        record_login_attempt(
            db,
            user_account_id=user.id,
            device_identifier=payload.device_identifier,
            success=False,
            failure_reason=exc.code,
            ip_address=ip_address,
        )
        db.commit()
        raise

    if needs_rehash(credential.password_hash):
        credential.password_hash = hash_password(payload.password)
        credential.password_changed_at = now
        credential.updated_by = user.id

    user_session, raw_refresh = create_session(
        db,
        user_account_id=user.id,
        device_identifier=payload.device_identifier,
        ip_address=ip_address,
        user_agent=user_agent,
        settings=settings,
        now=now,
    )
    access_token, expires_in = create_access_token(
        user_id=user.id,
        session_id=user_session.id,
        org_id=payload.organisation_id,
        settings=settings,
        now=now,
    )
    record_login_attempt(
        db,
        user_account_id=user.id,
        device_identifier=payload.device_identifier,
        success=True,
        ip_address=ip_address,
    )
    db.commit()

    return TokenPairResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        session_id=user_session.id,
    )


def refresh_user_tokens(
    db: Session,
    raw_refresh_token: str,
    *,
    settings: Settings,
) -> TokenPairResponse:
    """Rotate refresh token atomically and mint a fresh short-lived access token."""
    user_session, new_refresh, user = rotate_refresh_token(db, raw_refresh_token)
    access_token, expires_in = create_access_token(
        user_id=user.id,
        session_id=user_session.id,
        settings=settings,
    )
    db.commit()
    return TokenPairResponse(
        access_token=access_token,
        refresh_token=new_refresh,
        expires_in=expires_in,
        session_id=user_session.id,
    )


def logout_session(db: Session, principal: AuthPrincipal) -> None:
    """Revoke the caller's active session."""
    user_session = get_active_session_by_id(db, principal.session_id)
    if user_session is not None and user_session.user_account_id == principal.user_id:
        revoke_session(
            db,
            user_session,
            actor_user_id=principal.user_id,
            reason_code="logout",
        )
        db.commit()

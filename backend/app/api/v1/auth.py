"""Authentication API endpoints (`/api/v1/auth`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError
from app.database.session import get_db
from app.models.identity import UserAccount
from app.schemas.auth import (
    AuthPrincipal,
    ChangePasswordRequest,
    EmailActionRequest,
    EmailVerificationRequest,
    LifecycleMessageResponse,
    LoginRequest,
    PasswordResetRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenPairResponse,
    UserMeResponse,
)
from app.services.auth_service import (
    change_password,
    login_user,
    logout_session,
    refresh_user_tokens,
    register_user,
    request_email_verification,
    request_password_reset,
    reset_password_with_token,
    verify_email_with_token,
)
from app.services.email_service import (
    EmailProvider,
    UnconfiguredEmailProvider,
    get_email_provider,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> RegisterResponse:
    """Register a new user account with Argon2id password hashing."""
    user = register_user(db, payload)
    return RegisterResponse.model_validate(user)


@router.post("/login", response_model=TokenPairResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenPairResponse:
    """Authenticate user, enforce licensing device limits, and issue token pair."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("User-Agent")
    return login_user(
        db,
        payload,
        settings=settings,
        ip_address=client_ip,
        user_agent=user_agent,
    )


@router.post("/refresh", response_model=TokenPairResponse)
def refresh(
    payload: RefreshRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenPairResponse:
    """Atomically rotate refresh token and issue a fresh short-lived access token."""
    return refresh_user_tokens(db, payload.refresh_token, settings=settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Revoke the caller's active session."""
    logout_session(db, principal)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserMeResponse)
def get_me(
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> UserMeResponse:
    """Return the authenticated caller's safe profile, roles, and permissions."""
    user = db.get(UserAccount, principal.user_id)
    if user is None or user.deleted_at is not None:
        raise UnauthorizedError("Account is not active", code="account_inactive")
    return UserMeResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        phone_e164=user.phone_e164,
        phone_country_code=user.phone_country_code,
        account_status=user.account_status,
        email_verified_at=user.email_verified_at,
        phone_verified_at=user.phone_verified_at,
        preferred_language_id=user.preferred_language_id,
        active_org_id=principal.active_org_id,
        roles=sorted(principal.roles),
        permissions=sorted(principal.permissions),
        created_at=user.created_at,
    )


@router.post("/change-password", response_model=LifecycleMessageResponse)
def change_current_password(
    payload: ChangePasswordRequest,
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> LifecycleMessageResponse:
    """Change the caller's password and revoke all other active sessions."""
    revoked = change_password(
        db,
        principal=principal,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return LifecycleMessageResponse(
        message=f"Password updated. Revoked {revoked} other active session(s)."
    )


@router.post("/verify-email", response_model=RegisterResponse)
def verify_email(
    payload: EmailVerificationRequest,
    db: Annotated[Session, Depends(get_db)],
) -> RegisterResponse:
    """Consume a single-use email verification token (requires migration 0002)."""
    user = verify_email_with_token(db, raw_token=payload.token)
    return RegisterResponse.model_validate(user)


@router.post("/resend-verification", response_model=LifecycleMessageResponse)
def resend_verification(
    payload: EmailActionRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_provider: Annotated[EmailProvider, Depends(get_email_provider)],
) -> LifecycleMessageResponse:
    """Issue a new verification token without disclosing account existence."""
    client_ip = request.client.host if request.client else None
    request_email_verification(
        db,
        email=payload.email,
        settings=settings,
        email_provider=email_provider,
        ip_address=client_ip,
    )
    return LifecycleMessageResponse(
        message="If an unverified account matches that email, a verification link has been queued.",
        email_delivery_configured=not isinstance(email_provider, UnconfiguredEmailProvider),
    )


@router.post("/forgot-password", response_model=LifecycleMessageResponse)
def forgot_password(
    payload: EmailActionRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    email_provider: Annotated[EmailProvider, Depends(get_email_provider)],
) -> LifecycleMessageResponse:
    """Request a single-use password reset token without disclosing account existence."""
    client_ip = request.client.host if request.client else None
    request_password_reset(
        db,
        email=payload.email,
        settings=settings,
        email_provider=email_provider,
        ip_address=client_ip,
    )
    return LifecycleMessageResponse(
        message=(
            "If an eligible account matches that email, password reset instructions were queued."
        ),
        email_delivery_configured=not isinstance(email_provider, UnconfiguredEmailProvider),
    )


@router.post("/reset-password", response_model=LifecycleMessageResponse)
def reset_password(
    payload: PasswordResetRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> LifecycleMessageResponse:
    """Consume a reset token, update Argon2id password, and revoke all active sessions."""
    client_ip = request.client.host if request.client else None
    revoked = reset_password_with_token(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        ip_address=client_ip,
    )
    return LifecycleMessageResponse(
        message=f"Password reset complete. Revoked {revoked} active session(s)."
    )

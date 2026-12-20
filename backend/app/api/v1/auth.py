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
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenPairResponse,
    UserMeResponse,
)
from app.services.auth_service import (
    login_user,
    logout_session,
    refresh_user_tokens,
    register_user,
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

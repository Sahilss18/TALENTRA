"""Reusable FastAPI authentication and RBAC authorization dependencies."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.context import RequestContext, get_request_context, set_request_context
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.tokens import decode_access_token
from app.database.session import get_db
from app.models.identity import UserAccount
from app.schemas.auth import AuthPrincipal
from app.services.licensing_service import is_device_revoked
from app.services.rbac_service import (
    get_global_user_permissions,
    get_user_permissions,
    get_user_role_codes,
    has_global_permission,
    has_org_role_assignment,
)
from app.services.session_service import (
    get_active_session_by_id,
    revoke_all_user_sessions,
    revoke_session,
)

logger = logging.getLogger("talentra.authz")

_bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_principal_from_credentials(
    credentials: HTTPAuthorizationCredentials,
    db: Session,
    settings: Settings,
) -> AuthPrincipal:
    claims = decode_access_token(credentials.credentials, settings)

    user_session = get_active_session_by_id(db, claims.session_id)
    if user_session is None or user_session.user_account_id != claims.user_id:
        raise UnauthorizedError("Session is expired or revoked", code="session_ended")

    user = db.get(UserAccount, claims.user_id)
    if user is None or user.deleted_at is not None or user.account_status != "active":
        revoke_all_user_sessions(
            db,
            claims.user_id,
            actor_user_id=None,
            reason_code="account_inactive",
        )
        db.commit()
        raise UnauthorizedError("Account is not active", code="account_inactive")

    if is_device_revoked(db, user.id, user_session.device_identifier):
        revoke_session(
            db,
            user_session,
            actor_user_id=None,
            reason_code="device_revoked",
        )
        db.commit()
        raise UnauthorizedError("Device has been revoked", code="device_revoked")

    if claims.org_id is not None and not has_org_role_assignment(db, user.id, claims.org_id):
        raise ForbiddenError(
            "Organisation access is no longer valid",
            code="org_access_denied",
        )

    # NOTE: `permissions` merges global + active_org_id grants for display (/auth/me) ONLY.
    # Authorization guards MUST call get_global_user_permissions() / get_user_permissions()
    # explicitly rather than trusting this merged set.
    roles = get_user_role_codes(db, user.id, organisation_id=claims.org_id)
    permissions = get_user_permissions(db, user.id, organisation_id=claims.org_id)

    ctx = get_request_context()
    if ctx is not None:
        set_request_context(
            RequestContext(
                correlation_id=ctx.correlation_id,
                ip_address=ctx.ip_address,
                user_agent=ctx.user_agent,
                user_id=user.id,
                active_org_id=claims.org_id,
            )
        )

    return AuthPrincipal(
        user_id=user.id,
        session_id=user_session.id,
        email=user.email,
        display_name=user.display_name,
        active_org_id=claims.org_id,
        roles=roles,
        permissions=permissions,
    )


def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthPrincipal:
    """Validate Bearer JWT, active session, account status, device, and resolve RBAC."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedError("Authentication required", code="missing_credentials")
    return _resolve_principal_from_credentials(credentials, db, settings)


def get_optional_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthPrincipal | None:
    """Return AuthPrincipal if an Authorization header is provided, otherwise None."""
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedError("Authentication required", code="missing_credentials")
    return _resolve_principal_from_credentials(credentials, db, settings)


def _extract_required_org_id(request: Request, org_id_param: str) -> int:
    """Extract an explicitly configured organisation ID and fail closed if absent/invalid."""
    raw = request.path_params.get(org_id_param)
    if raw is None:
        raw = request.query_params.get(org_id_param)
    if raw is None:
        raise ForbiddenError("Organisation scope is required", code="org_access_denied")
    try:
        org_id = int(raw)
    except ValueError:
        raise ForbiddenError("Invalid organisation identifier", code="org_access_denied") from None
    if org_id <= 0:
        raise ForbiddenError("Invalid organisation identifier", code="org_access_denied")
    return org_id


def _assert_permissions(
    principal: AuthPrincipal,
    required: tuple[str, ...],
    granted: frozenset[str],
    *,
    scope: str,
) -> None:
    missing = [code for code in required if code not in granted]
    if missing:
        # Log missing internal codes server-side only; never leak them in 403 responses.
        logger.warning(
            "Authorization denied user_id=%s scope=%s active_org_id=%s missing=%s",
            principal.user_id,
            scope,
            principal.active_org_id,
            missing,
        )
        raise ForbiddenError(
            "Insufficient permissions",
            code="insufficient_permissions",
        )


def require_global_permissions(*permission_codes: str) -> Callable[..., AuthPrincipal]:
    """Enforce permissions granted ONLY via global roles (`user_role.organisation_id IS NULL`).

    Organisation-scoped roles NEVER satisfy global permissions, even if the user
    logged in with that organisation selected.
    """

    def _checker(
        principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
        db: Annotated[Session, Depends(get_db)],
    ) -> AuthPrincipal:
        global_granted = get_global_user_permissions(db, principal.user_id)
        _assert_permissions(principal, permission_codes, global_granted, scope="global")
        return principal

    return _checker


def require_permissions(
    *permission_codes: str,
    org_id_param: str | None = None,
) -> Callable[..., AuthPrincipal]:
    """Enforce RBAC permissions with safe-by-default scope handling.

    - When `org_id_param` is omitted, checks strictly global permissions
      (`organisation_id IS NULL`) so org-scoped roles cannot escalate globally.
    - When `org_id_param` is provided, requires that parameter to be present and
      valid (fails closed with 403 otherwise) and checks global + target-org permissions.
    """
    if org_id_param is None:
        return require_global_permissions(*permission_codes)

    def _checker(
        request: Request,
        principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
        db: Annotated[Session, Depends(get_db)],
    ) -> AuthPrincipal:
        target_org_id = _extract_required_org_id(request, org_id_param)
        granted = get_user_permissions(
            db,
            principal.user_id,
            organisation_id=target_org_id,
        )
        _assert_permissions(
            principal,
            permission_codes,
            granted,
            scope=f"org:{target_org_id}",
        )
        return principal

    return _checker


def require_self_or_permission(
    user_id_param: str,
    permission_code: str,
) -> Callable[..., AuthPrincipal]:
    """Allow access only to the owning user or a holder of a GLOBAL `permission_code`."""

    def _checker(
        request: Request,
        principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
        db: Annotated[Session, Depends(get_db)],
    ) -> AuthPrincipal:
        raw_user_id = request.path_params.get(user_id_param)
        try:
            target_user_id = int(raw_user_id) if raw_user_id is not None else -1
        except ValueError:
            raise ForbiddenError("Access denied", code="forbidden") from None

        if target_user_id == principal.user_id:
            return principal

        if has_global_permission(db, principal.user_id, permission_code):
            return principal

        raise ForbiddenError("Access denied", code="forbidden")

    return _checker

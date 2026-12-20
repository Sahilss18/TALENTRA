"""Session listing and revocation endpoints (`/api/v1/sessions`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal, require_self_or_permission
from app.core.exceptions import NotFoundError
from app.core.permissions import PERM_SESSION_READ, PERM_SESSION_REVOKE
from app.database.session import get_db
from app.models.identity import UserSession
from app.schemas.auth import AuthPrincipal, RevokeSessionRequest, SessionResponse
from app.services.rbac_service import has_global_permission
from app.services.session_service import list_user_sessions, revoke_session

router = APIRouter(prefix="/sessions", tags=["Sessions"])


@router.get("", response_model=list[SessionResponse])
def list_my_sessions(
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
    active_only: Annotated[bool, Query()] = True,
) -> list[SessionResponse]:
    """List the authenticated user's own sessions (never exposes token hashes)."""
    sessions = list_user_sessions(db, principal.user_id, active_only=active_only)
    return [SessionResponse.model_validate(s) for s in sessions]


@router.get("/users/{user_id}", response_model=list[SessionResponse])
def list_sessions_for_user(
    user_id: int,
    _principal: Annotated[
        AuthPrincipal, Depends(require_self_or_permission("user_id", PERM_SESSION_READ))
    ],
    db: Annotated[Session, Depends(get_db)],
    active_only: Annotated[bool, Query()] = True,
) -> list[SessionResponse]:
    """List sessions for a target user (owner or holder of global `session:read`)."""
    sessions = list_user_sessions(db, user_id, active_only=active_only)
    return [SessionResponse.model_validate(s) for s in sessions]


@router.post("/{session_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session_endpoint(
    session_id: int,
    payload: RevokeSessionRequest,
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Revoke caller's own session, or any session when caller holds global `session:revoke`."""
    user_session = db.get(UserSession, session_id)
    if user_session is None:
        raise NotFoundError("Session not found", code="session_not_found")

    is_owner = user_session.user_account_id == principal.user_id
    if not is_owner and not has_global_permission(
        db,
        principal.user_id,
        PERM_SESSION_REVOKE,
    ):
        # Return the same 404 as a nonexistent session to avoid session-ID enumeration.
        raise NotFoundError("Session not found", code="session_not_found")

    revoke_session(
        db,
        user_session,
        actor_user_id=principal.user_id,
        reason_code=payload.reason_code,
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

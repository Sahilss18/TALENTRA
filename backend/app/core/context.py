"""Per-request context stored in contextvars for logging, auditing, and auth."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class RequestContext:
    """Immutable metadata attached to the active request lifecycle."""

    correlation_id: str
    ip_address: str | None = None
    user_agent: str | None = None
    user_id: int | None = None
    active_org_id: int | None = None


_request_context_var: ContextVar[RequestContext | None] = ContextVar(
    "talentra_request_context",
    default=None,
)


def get_request_context() -> RequestContext | None:
    """Return the active RequestContext, or None outside a request."""
    return _request_context_var.get()


def set_request_context(ctx: RequestContext):
    """Set the active RequestContext and return the reset token."""
    return _request_context_var.set(ctx)


def reset_request_context(token) -> None:
    """Reset the active RequestContext using its token."""
    _request_context_var.reset(token)

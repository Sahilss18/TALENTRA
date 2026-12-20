"""HTTP middleware for correlation IDs, request context, and security headers."""

from __future__ import annotations

import logging
import re
import time
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.context import RequestContext, reset_request_context, set_request_context

logger = logging.getLogger("talentra.http")

CORRELATION_ID_HEADER = "X-Request-ID"
_SAFE_CORRELATION_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _extract_correlation_id(request: Request) -> str:
    candidate = request.headers.get(CORRELATION_ID_HEADER, "").strip()
    if candidate and _SAFE_CORRELATION_ID.match(candidate):
        return candidate
    return str(uuid4())


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Populate RequestContext, emit timing log, and add baseline security headers."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        correlation_id = _extract_correlation_id(request)
        client_ip = request.client.host if request.client else None
        user_agent = request.headers.get("User-Agent")

        ctx = RequestContext(
            correlation_id=correlation_id,
            ip_address=client_ip,
            user_agent=user_agent,
        )
        token = set_request_context(ctx)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            reset_request_context(token)

        response.headers[CORRELATION_ID_HEADER] = correlation_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")

        logger.info(
            "%s %s -> %s (%.2fms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

"""Top-level API v1 router aggregator.

Each team member exports a domain router and mounts it here once to minimize
merge conflicts across branches.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import health

api_router = APIRouter()
api_router.include_router(health.router)

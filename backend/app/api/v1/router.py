"""Top-level API v1 router aggregator.

Each team member exports a domain router and mounts it here once to minimize
merge conflicts across branches.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    devices,
    health,
    licensing,
    master_data,
    organisations,
    rbac,
    sessions,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(sessions.router)
api_router.include_router(devices.router)
api_router.include_router(master_data.router)
api_router.include_router(organisations.router)
api_router.include_router(admin.router)
api_router.include_router(rbac.router)
api_router.include_router(licensing.router)

"""SQLAlchemy 2.0 declarative Base, managed schemas, and naming convention."""

from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# All 14 schemas defined in docs/reference/talentra-001_initial_schema.sql.
MANAGED_SCHEMAS: tuple[str, ...] = (
    "master",
    "identity",
    "organisation",
    "profile",
    "jobs",
    "ai",
    "transparency",
    "sourcing",
    "gig",
    "billing",
    "licensing",
    "comms",
    "analytics",
    "integration",
)

# Deterministic naming aligned with Hackathon Docket Rule Group 1.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "idx_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Root declarative base shared across all four team members' models.

    Never call Base.metadata.create_all() in application startup.
    All schema changes must go through Alembic migrations.
    """

    metadata = MetaData(naming_convention=NAMING_CONVENTION)

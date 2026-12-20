"""ORM model registry.

Domain models will be imported here starting in Phase 2 so Alembic and
SQLAlchemy mappers discover them reliably without circular imports.
"""

from app.database.base import Base

__all__ = ["Base"]

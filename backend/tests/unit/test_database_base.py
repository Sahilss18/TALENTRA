"""Tests for SQLAlchemy Base, naming convention, and shared mixins."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import Integer, MetaData, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.core.exceptions import ImmutableRecordError
from app.database.base import MANAGED_SCHEMAS, NAMING_CONVENTION, Base
from app.database.mixins import (
    AuditColumnsMixin,
    IdentityPKMixin,
    ImmutableMixin,
    SoftDeleteMixin,
    active_only,
    install_immutability_guard,
)


class _LocalBase(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _DummySoft(_LocalBase, SoftDeleteMixin):
    __tablename__ = "dummy_soft"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50))


class _DummyImmutable(_LocalBase, ImmutableMixin):
    __tablename__ = "dummy_immutable"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    note: Mapped[str] = mapped_column(String(50))


def test_managed_schemas_contains_all_14_schemas():
    assert len(MANAGED_SCHEMAS) == 14
    assert "identity" in MANAGED_SCHEMAS
    assert "master" in MANAGED_SCHEMAS
    assert "licensing" in MANAGED_SCHEMAS
    assert "integration" in MANAGED_SCHEMAS


def test_base_uses_docket_naming_convention():
    assert Base.metadata.naming_convention["uq"].startswith("uq_")
    assert Base.metadata.naming_convention["ix"].startswith("idx_")
    assert Base.metadata.naming_convention["fk"].startswith("fk_")


def test_audit_and_identity_pk_mixins_define_expected_columns():
    assert hasattr(IdentityPKMixin, "id")
    for col in ("created_at", "created_by", "updated_at", "updated_by"):
        assert hasattr(AuditColumnsMixin, col)


def test_soft_delete_active_only_helper():
    stmt = active_only(select(_DummySoft), _DummySoft)
    compiled = str(stmt)
    assert "deleted_at IS NULL" in compiled
    obj = _DummySoft(id=1, name="x", deleted_at=datetime.now(UTC))
    assert obj.is_deleted is True


def test_immutability_guard_blocks_update_and_delete():
    install_immutability_guard(Session)
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    _LocalBase.metadata.create_all(engine)

    with Session(engine) as session:
        rec = _DummyImmutable(id=1, note="initial")
        session.add(rec)
        session.commit()

    with Session(engine) as session:
        loaded = session.get(_DummyImmutable, 1)
        assert loaded is not None
        loaded.note = "mutated"
        with pytest.raises(ImmutableRecordError):
            session.flush()
        session.rollback()

    with Session(engine) as session:
        loaded = session.get(_DummyImmutable, 1)
        assert loaded is not None
        session.delete(loaded)
        with pytest.raises(ImmutableRecordError):
            session.flush()
        session.rollback()

    engine.dispose()

"""SQLAlchemy 2.0 ORM models for the `master` schema (12 tables)."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import AuditColumnsMixin, IdentityPKMixin

SCHEMA = "master"


class Country(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "country"
    __table_args__ = {"schema": SCHEMA}

    iso2: Mapped[str] = mapped_column(CHAR(2), nullable=False, unique=True)
    iso3: Mapped[str | None] = mapped_column(CHAR(3), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )

    states: Mapped[list[State]] = relationship(back_populates="country")


class State(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "state"
    __table_args__ = (
        UniqueConstraint("country_id", "name"),
        {"schema": SCHEMA},
    )

    country_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("master.country.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )

    country: Mapped[Country] = relationship(back_populates="states")
    cities: Mapped[list[City]] = relationship(back_populates="state")


class City(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "city"
    __table_args__ = (
        UniqueConstraint("state_id", "name"),
        CheckConstraint("latitude IS NULL OR latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint(
            "longitude IS NULL OR longitude BETWEEN -180 AND 180",
            name="longitude_range",
        ),
        {"schema": SCHEMA},
    )

    state_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("master.state.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    source_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_place_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )

    state: Mapped[State] = relationship(back_populates="cities")


class Skill(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "skill"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    category_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )


class Qualification(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "qualification"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    level_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )


class Industry(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "industry"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )

    job_roles: Mapped[list[JobRole]] = relationship(back_populates="industry")


class JobRole(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "job_role"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    industry_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("master.industry.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )

    industry: Mapped[Industry | None] = relationship(back_populates="job_roles")


class Language(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "language"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(12), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )


class LookupType(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "lookup_type"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)

    values: Mapped[list[LookupValue]] = relationship(back_populates="lookup_type")


class LookupValue(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "lookup_value"
    __table_args__ = (
        UniqueConstraint("lookup_type_id", "code"),
        {"schema": SCHEMA},
    )

    lookup_type_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("master.lookup_type.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0"), default=0
    )

    lookup_type: Mapped[LookupType] = relationship(back_populates="values")
    translations: Mapped[list[LookupValueTranslation]] = relationship(
        back_populates="lookup_value",
        cascade="all, delete-orphan",
    )


class LookupValueTranslation(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "lookup_value_translation"
    __table_args__ = (
        UniqueConstraint("lookup_value_id", "language_id"),
        {"schema": SCHEMA},
    )

    lookup_value_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("master.lookup_value.id", ondelete="CASCADE"),
        nullable=False,
    )
    language_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("master.language.id", ondelete="RESTRICT"),
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)

    lookup_value: Mapped[LookupValue] = relationship(back_populates="translations")
    language: Mapped[Language] = relationship()


class UiTranslation(IdentityPKMixin, AuditColumnsMixin, Base):
    __tablename__ = "ui_translation"
    __table_args__ = (
        UniqueConstraint("translation_key", "language_id"),
        {"schema": SCHEMA},
    )

    translation_key: Mapped[str] = mapped_column(String(180), nullable=False)
    language_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("master.language.id", ondelete="RESTRICT"),
        nullable=False,
    )
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)

    language: Mapped[Language] = relationship()


__all__ = [
    "City",
    "Country",
    "Industry",
    "JobRole",
    "Language",
    "LookupType",
    "LookupValue",
    "LookupValueTranslation",
    "Qualification",
    "Skill",
    "State",
    "UiTranslation",
]

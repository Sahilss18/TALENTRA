"""SQLAlchemy model for candidate profiles."""

from __future__ import annotations

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.database.mixins import (
    AuditColumnsMixin,
    IdentityPKMixin,
    SoftDeleteMixin,
)


class CandidateProfile(
    IdentityPKMixin,
    AuditColumnsMixin,
    SoftDeleteMixin,
    Base,
):
    """Candidate's professional profile."""

    __tablename__ = "candidate_profile"

    __table_args__ = (
        CheckConstraint(
            "total_experience_months >= 0",
            name="experience_non_negative",
        ),
        CheckConstraint(
            "completion_score BETWEEN 0 AND 100",
            name="completion_score_valid",
        ),
        CheckConstraint(
            "(current_salary IS NULL) = "
            "(current_salary_currency IS NULL)",
            name="current_salary_currency_pair",
        ),
        CheckConstraint(
            "(expected_salary IS NULL) = "
            "(expected_salary_currency IS NULL)",
            name="expected_salary_currency_pair",
        ),
        {"schema": "profile"},
    )

    user_account_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identity.user_account.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )

    headline: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    summary: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    date_of_birth: Mapped[Date | None] = mapped_column(
        Date,
        nullable=True,
    )

    current_city_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("master.city.id", ondelete="SET NULL"),
        nullable=True,
    )

    total_experience_months: Mapped[int] = mapped_column(
    nullable=False,
    default=0,
    server_default="0",
    )
    

    current_salary: Mapped[float | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )

    current_salary_currency: Mapped[str | None] = mapped_column(
        CHAR(3),
        nullable=True,
    )

    expected_salary: Mapped[float | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )

    expected_salary_currency: Mapped[str | None] = mapped_column(
        CHAR(3),
        nullable=True,
    )

    availability_code: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    profile_visibility: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="private",
        server_default="private",
    )

    completion_score: Mapped[float] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=0,
        server_default="0",
    )
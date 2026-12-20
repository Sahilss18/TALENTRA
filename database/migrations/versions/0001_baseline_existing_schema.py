"""Baseline marker for the existing verified Neon PostgreSQL 18.7 schema.

Revision ID: 0001_baseline_existing_schema
Revises: None
Create Date: 2026-12-20

IMPORTANT:
  This revision intentionally executes NO DDL. The live Neon database already
  contains the 14 schemas, 119 tables, 1 view, 4 functions, 8 triggers, and
  pgvector columns from `docs/reference/talentra-001_initial_schema.sql`.

  DO NOT run `upgrade` on a blank database expecting this marker to create the
  initial schema. On an existing Neon database that has already been verified
  against `docs/proposals/neon-schema-drift-report.json`, an authorized operator
  stamps this revision once after review:

      alembic -c backend/alembic.ini stamp 0001_baseline_existing_schema

  On a brand-new empty PostgreSQL database, apply the approved baseline SQL
  script first, then stamp this revision before upgrading to `0002+`.
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0001_baseline_existing_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No-op baseline marker for the existing verified Talentra schema."""


def downgrade() -> None:
    """No-op baseline marker; never drops the pre-existing database schema."""

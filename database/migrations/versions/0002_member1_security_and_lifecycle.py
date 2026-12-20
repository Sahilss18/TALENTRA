"""Member 1 additive security, lifecycle, invitation, and indexing enhancements.

Revision ID: 0002_member1_security_and_lifecycle
Revises: 0001_baseline_existing_schema
Create Date: 2026-12-20

Changes (all additive and reversible; DO NOT apply to Neon without review):
  1. Create `identity.auth_token` (email verification & password reset tokens).
  2. Create `identity.organisation_invitation` (single-use hashed invitations).
  3. Create `identity.system_error` (redacted structured application error logs).
  4. Add nullable `identity.audit_event.organisation_id` + index.
  5. Add nullable `identity.user_session.token_family_id` + index.
  6. Add `licensing.login_attempt` lookup indexes for brute-force lockout checks.
  7. Add partial unique index `uq_user_role_global` on
     `identity.user_role (user_account_id, role_id) WHERE organisation_id IS NULL`.
     Pre-check: run `python scripts/bootstrap_rbac.py sync --dry-run` (from `backend/`)
     to verify no duplicate global `user_role` rows exist before upgrading.
  8. Replace `licensing.enforce_seat_limit()` and trigger `trg_enforce_seat_limit`
     so it guards `BEFORE INSERT OR UPDATE OF released_at, licence_id` and excludes
     `NEW.id` during `UPDATE` (preventing false self-counting on full licences).

Note: This file was authored for review and offline verification. It has NOT been
executed against Neon.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_member1_security_and_lifecycle"
down_revision: str | None = "0001_baseline_existing_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. identity.auth_token
    op.create_table(
        "auth_token",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_account_id", sa.BigInteger(), nullable=False),
        sa.Column("token_purpose", sa.String(length=40), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_ip", postgresql.INET(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "token_purpose IN ('email_verification','password_reset')",
            name="token_purpose_valid",
        ),
        sa.ForeignKeyConstraint(
            ["user_account_id"],
            ["identity.user_account.id"],
            name="fk_auth_token_user_account_id_user_account",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_auth_token"),
        sa.UniqueConstraint("token_hash", name="uq_auth_token_token_hash"),
        schema="identity",
    )
    op.create_index(
        "idx_auth_token_user_purpose",
        "auth_token",
        ["user_account_id", "token_purpose"],
        schema="identity",
    )

    # 2. identity.organisation_invitation
    op.create_table(
        "organisation_invitation",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("invitee_email", sa.String(length=254), nullable=False),
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("invited_by", sa.BigInteger(), nullable=True),
        sa.Column("accepted_by", sa.BigInteger(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending','accepted','rejected','revoked','expired')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["identity.role.id"],
            name="fk_organisation_invitation_role_id_role",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["identity.user_account.id"],
            name="fk_organisation_invitation_invited_by_user_account",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by"],
            ["identity.user_account.id"],
            name="fk_organisation_invitation_accepted_by_user_account",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organisation_invitation"),
        sa.UniqueConstraint("token_hash", name="uq_organisation_invitation_token_hash"),
        schema="identity",
    )
    op.create_index(
        "idx_org_invitation_org_email",
        "organisation_invitation",
        ["organisation_id", "invitee_email"],
        schema="identity",
    )

    # 3. identity.system_error
    op.create_table(
        "system_error",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("correlation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "severity",
            sa.String(length=20),
            server_default=sa.text("'ERROR'"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=100), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("route", sa.String(length=255), nullable=True),
        sa.Column("http_method", sa.String(length=10), nullable=True),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "context_data",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_system_error"),
        schema="identity",
    )
    op.create_index(
        "idx_system_error_occurred",
        "system_error",
        ["occurred_at"],
        schema="identity",
    )
    op.create_index(
        "idx_system_error_correlation",
        "system_error",
        ["correlation_id"],
        schema="identity",
    )

    # 4. identity.audit_event.organisation_id (nullable for backward compatibility)
    op.add_column(
        "audit_event",
        sa.Column("organisation_id", sa.BigInteger(), nullable=True),
        schema="identity",
    )
    op.create_index(
        "idx_audit_event_org_occurred",
        "audit_event",
        ["organisation_id", sa.text("occurred_at DESC")],
        postgresql_where=sa.text("organisation_id IS NOT NULL"),
        schema="identity",
    )

    # 5. identity.user_session.token_family_id
    op.add_column(
        "user_session",
        sa.Column("token_family_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema="identity",
    )
    op.create_index(
        "idx_user_session_token_family",
        "user_session",
        ["token_family_id"],
        postgresql_where=sa.text("token_family_id IS NOT NULL"),
        schema="identity",
    )

    # 6. licensing.login_attempt lockout lookup indexes
    op.create_index(
        "idx_login_attempt_user_time",
        "login_attempt",
        ["user_account_id", sa.text("attempted_at DESC")],
        schema="licensing",
    )
    op.create_index(
        "idx_login_attempt_ip_time",
        "login_attempt",
        ["ip_address", sa.text("attempted_at DESC")],
        schema="licensing",
    )

    # 7. Partial unique index preventing duplicate global roles (NULL organisation_id)
    op.create_index(
        "uq_user_role_global",
        "user_role",
        ["user_account_id", "role_id"],
        unique=True,
        postgresql_where=sa.text("organisation_id IS NULL"),
        schema="identity",
    )

    # 8. Fix existing seat-limit trigger name (trg_enforce_seat_limit) & exclude NEW.id on UPDATE
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'licensing' AND p.proname = 'enforce_seat_limit'
            ) THEN
                CREATE OR REPLACE FUNCTION licensing.enforce_seat_limit()
                RETURNS trigger LANGUAGE plpgsql AS $fn$
                DECLARE
                    v_limit INTEGER;
                    v_count INTEGER;
                BEGIN
                    IF NEW.released_at IS NULL THEN
                        SELECT max_users INTO v_limit
                        FROM licensing.licence
                        WHERE id = NEW.licence_id
                        FOR UPDATE;

                        SELECT count(*) INTO v_count
                        FROM licensing.seat_allocation
                        WHERE licence_id = NEW.licence_id
                          AND released_at IS NULL
                          AND (TG_OP = 'INSERT' OR id <> NEW.id);

                        IF v_count >= v_limit THEN
                            RAISE EXCEPTION 'licence user-seat limit reached';
                        END IF;
                    END IF;
                    RETURN NEW;
                END;
                $fn$;

                DROP TRIGGER IF EXISTS trg_enforce_seat_limit ON licensing.seat_allocation;
                CREATE TRIGGER trg_enforce_seat_limit
                BEFORE INSERT OR UPDATE OF released_at, licence_id
                ON licensing.seat_allocation
                FOR EACH ROW
                EXECUTE FUNCTION licensing.enforce_seat_limit();
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'licensing' AND p.proname = 'enforce_seat_limit'
            ) THEN
                DROP TRIGGER IF EXISTS trg_enforce_seat_limit ON licensing.seat_allocation;
                CREATE OR REPLACE FUNCTION licensing.enforce_seat_limit()
                RETURNS trigger LANGUAGE plpgsql AS $fn$
                DECLARE
                    v_limit INTEGER;
                    v_count INTEGER;
                BEGIN
                    IF NEW.released_at IS NULL THEN
                        SELECT max_users INTO v_limit
                        FROM licensing.licence
                        WHERE id = NEW.licence_id
                        FOR UPDATE;

                        SELECT count(*) INTO v_count
                        FROM licensing.seat_allocation
                        WHERE licence_id = NEW.licence_id
                          AND released_at IS NULL;

                        IF v_count >= v_limit THEN
                            RAISE EXCEPTION 'licence user-seat limit reached';
                        END IF;
                    END IF;
                    RETURN NEW;
                END;
                $fn$;

                CREATE TRIGGER trg_enforce_seat_limit
                BEFORE INSERT
                ON licensing.seat_allocation
                FOR EACH ROW
                EXECUTE FUNCTION licensing.enforce_seat_limit();
            END IF;
        END $$
        """
    )
    op.drop_index("uq_user_role_global", table_name="user_role", schema="identity")
    op.drop_index("idx_login_attempt_ip_time", table_name="login_attempt", schema="licensing")
    op.drop_index("idx_login_attempt_user_time", table_name="login_attempt", schema="licensing")
    op.drop_index(
        "idx_user_session_token_family",
        table_name="user_session",
        schema="identity",
    )
    op.drop_column("user_session", "token_family_id", schema="identity")
    op.drop_index(
        "idx_audit_event_org_occurred",
        table_name="audit_event",
        schema="identity",
    )
    op.drop_column("audit_event", "organisation_id", schema="identity")
    op.drop_index("idx_system_error_correlation", table_name="system_error", schema="identity")
    op.drop_index("idx_system_error_occurred", table_name="system_error", schema="identity")
    op.drop_table("system_error", schema="identity")
    op.drop_index(
        "idx_org_invitation_org_email",
        table_name="organisation_invitation",
        schema="identity",
    )
    op.drop_table("organisation_invitation", schema="identity")
    op.drop_index("idx_auth_token_user_purpose", table_name="auth_token", schema="identity")
    op.drop_table("auth_token", schema="identity")


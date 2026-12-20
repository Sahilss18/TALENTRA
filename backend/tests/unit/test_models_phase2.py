"""Phase 2 ORM mapping, metadata parity, and FK resolution tests (no Neon required)."""

from __future__ import annotations

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import configure_mappers

from app.database.mixins import ImmutableMixin, SoftDeleteMixin
from app.models import (
    AuditEvent,
    Base,
    ConsentRecord,
    Credential,
    UserAccount,
    UserSession,
)
from scripts.inspect_neon_schema import (
    REFERENCE_SQL_PATH,
    normalize_type,
    parse_reference_sql,
)

MEMBER1_SCHEMAS = ("master", "identity", "licensing")

EXPECTED_CROSS_SCHEMA_FKS = {
    ("identity.user_role", "organisation_id", "organisation.organisation.id"),
    (
        "identity.candidate_organisation_block",
        "candidate_profile_id",
        "profile.candidate_profile.id",
    ),
    (
        "identity.candidate_organisation_block",
        "organisation_id",
        "organisation.organisation.id",
    ),
    ("licensing.licence", "subscription_id", "billing.subscription.id"),
}


def test_all_28_member1_tables_are_registered():
    registered = set(Base.metadata.tables.keys())

    by_schema = {
        schema: sorted(
            table for table in registered
            if table.startswith(f"{schema}.")
        )
        for schema in MEMBER1_SCHEMAS
    }

    assert len(by_schema["master"]) == 12
    assert len(by_schema["identity"]) == 11
    assert len(by_schema["licensing"]) == 5

    member1_registered = {
        table
        for table in registered
        if table.split(".", 1)[0] in MEMBER1_SCHEMAS
    }

    assert len(member1_registered) == 28


def test_mappers_configure_cleanly_without_circular_or_ambiguous_fk_errors():
    configure_mappers()


def test_member1_columns_types_and_nullability_match_reference_and_live_neon():
    ref = parse_reference_sql(REFERENCE_SQL_PATH)

    expected_tables = sorted(
        table
        for table in ref["tables"]
        if table.split(".", 1)[0] in MEMBER1_SCHEMAS
    )

    registered_member1_tables = sorted(
        table
        for table in Base.metadata.tables.keys()
        if table.split(".", 1)[0] in MEMBER1_SCHEMAS
    )

    assert registered_member1_tables == expected_tables

    for fq_table in expected_tables:
        sa_table = Base.metadata.tables[fq_table]
        ref_cols = ref["table_details"][fq_table]["columns"]

        assert set(sa_table.columns.keys()) == set(ref_cols.keys()), (
            f"Column mismatch on {fq_table}"
        )

        # Primary key parity.
        sa_pk = [col.name for col in sa_table.primary_key.columns]

        assert sa_pk == ref["table_details"][fq_table]["primary_key"], (
            f"PK mismatch on {fq_table}"
        )

        for col_name, ref_info in ref_cols.items():
            sa_col = sa_table.columns[col_name]

            assert bool(sa_col.nullable) == bool(ref_info["is_nullable"]), (
                f"Nullability mismatch on {fq_table}.{col_name}"
            )

            # Live Neon reports timestamptz for every timestamp column.
            expected_type = (
                "timestamptz"
                if ref_info["type"] == "timestamp"
                else ref_info["type"]
            )

            if isinstance(sa_col.type, DateTime):
                assert sa_col.type.timezone is True, (
                    f"{fq_table}.{col_name} must be timestamptz"
                )
                actual_type = "timestamptz"
            else:
                actual_type = normalize_type(sa_col.type.compile())

                if actual_type == "character":
                    actual_type = "char"

            assert actual_type == expected_type, (
                f"Type mismatch on {fq_table}.{col_name}: "
                f"{actual_type} != {expected_type}"
            )


def test_foreign_keys_resolve_internally_and_list_exact_cross_schema_targets():
    cross_schema: set[tuple[str, str, str]] = set()

    for fq_table, sa_table in Base.metadata.tables.items():
        for fk in sa_table.foreign_keys:
            target = fk.target_fullname
            target_table = target.rsplit(".", 1)[0]

            if target_table.split(".", 1)[0] in MEMBER1_SCHEMAS:
                # Internal FK must resolve cleanly to a mapped Column object.
                assert fk.column is not None
                assert fk.column.table.fullname == target_table
            else:
                cross_schema.add((fq_table, fk.parent.name, target))

    assert cross_schema == EXPECTED_CROSS_SCHEMA_FKS


def test_postgresql_specific_types_indexes_and_model_mixins():
    assert isinstance(
        Base.metadata.tables["identity.user_session"].c.ip_address.type,
        INET,
    )
    assert isinstance(
        Base.metadata.tables["identity.audit_event"].c.ip_address.type,
        INET,
    )
    assert isinstance(
        Base.metadata.tables["identity.audit_event"].c.correlation_id.type,
        UUID,
    )
    assert isinstance(
        Base.metadata.tables["identity.audit_event"].c.before_data.type,
        JSONB,
    )
    assert isinstance(
        Base.metadata.tables["identity.consent_record"].c.metadata.type,
        JSONB,
    )
    assert isinstance(
        Base.metadata.tables["licensing.login_attempt"].c.ip_address.type,
        INET,
    )

    assert issubclass(AuditEvent, ImmutableMixin)
    assert issubclass(ConsentRecord, ImmutableMixin)
    assert issubclass(UserAccount, SoftDeleteMixin)

    assert "metadata" in Base.metadata.tables["identity.consent_record"].columns
    assert hasattr(ConsentRecord, "consent_metadata")

    # Sensitive secret columns must be excluded from ORM repr.
    assert Credential.__table__.c.password_hash is not None

    cred = Credential(
        user_account_id=1,
        credential_type="password",
        password_hash="secret-hash",
    )
    assert "secret-hash" not in repr(cred)

    sess = UserSession(
        device_identifier="dev-1",
        refresh_token_hash="secret-rt",
    )
    assert "secret-rt" not in repr(sess)

    # Explicit partial/composite indexes present.
    session_idx = {
        ix.name for ix in Base.metadata.tables["identity.user_session"].indexes
    }
    audit_idx = {
        ix.name for ix in Base.metadata.tables["identity.audit_event"].indexes
    }
    seat_idx = {
        ix.name for ix in Base.metadata.tables["licensing.seat_allocation"].indexes
    }

    assert "idx_user_session_active" in session_idx
    assert "idx_audit_event_entity" in audit_idx
    assert {"uq_active_seat_user", "uq_active_user_licence_seat"}.issubset(
        seat_idx
    )
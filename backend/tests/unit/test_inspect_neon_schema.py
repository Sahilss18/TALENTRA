"""Unit tests for read-only Neon schema inspection & drift comparison (no Neon required)."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from scripts.inspect_neon_schema import (
    REFERENCE_SQL_PATH,
    SchemaInspectionError,
    _build_readonly_engine,
    assert_read_only_sql,
    collect_secret_fragments,
    compute_drift,
    inspect_live_database,
    main,
    normalize_type,
    parse_reference_sql,
    sanitize_error_message,
)


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalar_one(self) -> Any:
        return self._rows[0][0]

    def fetchall(self) -> list[Any]:
        return self._rows

    def __iter__(self):
        return iter(self._rows)


class _FakeConnection:
    """In-memory fake SQLAlchemy Connection returning scripted catalog results."""

    def __init__(
        self,
        *,
        transaction_read_only: str = "on",
        catalog_overrides: dict[str, list[Any]] | None = None,
        fail_on_query: Exception | None = None,
    ) -> None:
        self.transaction_read_only = transaction_read_only
        self.catalog_overrides = catalog_overrides or {}
        self.fail_on_query = fail_on_query
        self.executed_sql: list[str] = []
        self.rolled_back = False
        self.committed = False

    def __enter__(self) -> _FakeConnection:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def rollback(self) -> None:
        self.rolled_back = True

    def commit(self) -> None:
        self.committed = True

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _FakeResult:
        sql = str(statement).strip()
        self.executed_sql.append(sql)
        if self.fail_on_query is not None:
            raise self.fail_on_query

        lower = " ".join(sql.lower().split())
        if lower == "show transaction_read_only":
            return _FakeResult([(self.transaction_read_only,)])
        if lower == "show server_version":
            return _FakeResult([("16.4 (Neon)",)])
        if "from pg_extension" in lower:
            return _FakeResult(
                self.catalog_overrides.get("extensions", [("btree_gist",), ("vector",)])
            )
        if "from information_schema.schemata" in lower:
            return _FakeResult(self.catalog_overrides.get("schemas", [("identity",)]))
        if "table_type = 'base table'" in lower:
            return _FakeResult(self.catalog_overrides.get("tables", [("identity", "user_account")]))
        if "from information_schema.views" in lower:
            return _FakeResult(self.catalog_overrides.get("views", []))
        if "from pg_proc" in lower:
            return _FakeResult(self.catalog_overrides.get("functions", []))
        if "from information_schema.triggers" in lower:
            return _FakeResult(self.catalog_overrides.get("triggers", []))
        if "from pg_attribute a" in lower:
            return _FakeResult(
                self.catalog_overrides.get(
                    "columns",
                    [
                        ("identity", "user_account", "id", "bigint", False),
                        ("identity", "user_account", "email", "character varying(254)", False),
                        (
                            "identity",
                            "user_account",
                            "created_at",
                            "timestamp with time zone",
                            False,
                        ),
                        ("identity", "user_account", "created_by", "bigint", True),
                        (
                            "identity",
                            "user_account",
                            "updated_at",
                            "timestamp with time zone",
                            False,
                        ),
                        ("identity", "user_account", "updated_by", "bigint", True),
                    ],
                )
            )
        if "c.contype = 'p'" in lower:
            return _FakeResult(
                self.catalog_overrides.get(
                    "pks", [("identity", "user_account", "user_account_pkey", ["id"])]
                )
            )
        if "c.contype = 'u'" in lower:
            return _FakeResult(
                self.catalog_overrides.get(
                    "uniques", [("identity", "user_account", "user_account_email_key", ["email"])]
                )
            )
        if "c.contype = 'f'" in lower:
            return _FakeResult(self.catalog_overrides.get("fks", []))
        if "from pg_index ix" in lower:
            return _FakeResult(self.catalog_overrides.get("indexes", []))
        if "c.relrowsecurity = true" in lower:
            return _FakeResult(self.catalog_overrides.get("rls", []))
        if "alembic_version" in lower:
            return _FakeResult(self.catalog_overrides.get("alembic", [(False,)]))
        raise AssertionError(f"Unexpected SQL executed in test: {sql}")


class _FakeEngine:
    def __init__(self, conn: _FakeConnection) -> None:
        self._conn = conn
        self.disposed = False

    def connect(self) -> _FakeConnection:
        return self._conn

    def dispose(self) -> None:
        self.disposed = True


def _sample_matching_pair(tmp_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    sql = """
    CREATE EXTENSION IF NOT EXISTS vector;
    CREATE SCHEMA IF NOT EXISTS identity;
    CREATE TABLE identity.item (
      id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      code VARCHAR(40) NOT NULL UNIQUE,
      amount NUMERIC(14,2),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      created_by BIGINT,
      updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      updated_by BIGINT,
      CHECK (amount IS NULL OR amount >= 0)
    );
    CREATE INDEX idx_item_code ON identity.item(code);
    """
    sql_file = tmp_path / "sample.sql"
    sql_file.write_text(sql, encoding="utf-8")
    ref = parse_reference_sql(sql_file)
    live = {
        "read_only_verified": True,
        "server_version": "16.4",
        "extensions": ["vector"],
        "schemas": ["identity"],
        "tables": ["identity.item"],
        "views": [],
        "functions": [],
        "triggers": [],
        "table_details": deepcopy(ref["table_details"]),
        "indexes": deepcopy(ref["indexes"]),
        "unparsed_live_indexes": [],
        "tables_missing_section_14a_audit_columns": [],
        "rls_enabled_tables": [],
        "vector_columns": [],
        "identity_user_account_fks": [],
        "duplicate_fk_signatures": [],
        "alembic_version_table_exists": False,
    }
    return ref, live


# --- Read-only guards ---


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE foo (id int)",
        "DROP TABLE identity.user_account",
        "ALTER TABLE identity.user_account ADD COLUMN x int",
        "INSERT INTO identity.user_account VALUES (1)",
        "UPDATE identity.user_account SET email = 'x'",
        "DELETE FROM identity.user_account",
        "TRUNCATE identity.user_account",
        "GRANT ALL ON ALL TABLES IN SCHEMA public TO app",
        "REVOKE SELECT ON identity.user_account FROM app",
        "DO $$ BEGIN PERFORM 1; END $$;",
        "SELECT 1; DROP TABLE foo;",
        "   ",
        "COPY foo TO STDOUT",
        "VACUUM ANALYZE",
    ],
)
def test_assert_read_only_sql_blocks_ddl_dml_and_multi_statements(sql: str):
    with pytest.raises(SchemaInspectionError):
        assert_read_only_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "SHOW transaction_read_only",
        "WITH cte AS (SELECT id FROM pg_class) SELECT * FROM cte",
        "/* comment */ SELECT 'DROP TABLE fake' AS label",
    ],
)
def test_assert_read_only_sql_allows_safe_queries(sql: str):
    assert_read_only_sql(sql)


def test_readonly_engine_sets_postgresql_readonly_execution_option():
    engine = _build_readonly_engine("postgresql+psycopg://u:p@localhost:5432/talentra")
    try:
        assert engine.get_execution_options().get("postgresql_readonly") is True
    finally:
        engine.dispose()


def test_inspect_live_database_checks_readonly_first_and_rolls_back():
    conn = _FakeConnection(transaction_read_only="on")
    engine = _FakeEngine(conn)
    live = inspect_live_database("postgresql+psycopg://u:s3cr3t@localhost/db", engine=engine)  # type: ignore[arg-type]

    assert live["read_only_verified"] is True
    assert conn.executed_sql[0].upper() == "SHOW TRANSACTION_READ_ONLY"
    assert conn.rolled_back is True
    assert conn.committed is False
    # Injected engine is managed by the caller.
    assert engine.disposed is False
    # Normalized type conversion from pg_attribute format_type.
    assert live["table_details"]["identity.user_account"]["columns"]["email"] == {
        "type": "varchar(254)",
        "is_nullable": False,
    }


def test_inspect_live_database_aborts_if_server_not_readonly():
    conn = _FakeConnection(transaction_read_only="off")
    engine = _FakeEngine(conn)
    with pytest.raises(SchemaInspectionError, match="NOT read-only"):
        inspect_live_database("postgresql+psycopg://u:p@localhost/db", engine=engine)  # type: ignore[arg-type]

    assert conn.executed_sql == ["SHOW transaction_read_only"]
    assert conn.rolled_back is True
    assert conn.committed is False


# --- Error sanitization ---


def test_sanitize_error_message_scrubs_urls_credentials_and_query_params():
    url = "postgresql+psycopg://neon_admin:SuperSecret!99@ep-cool.neon.tech/neondb?sslmode=require&apikey=abc123token"
    fragments = collect_secret_fragments(url)
    raw = (
        f"connection failed for {url}; dsn='host=ep-cool.neon.tech password=SuperSecret!99 "
        "token=xyz987'; extra=?channel_binding=require"
    )
    cleaned = sanitize_error_message(RuntimeError(raw), fragments)

    for secret in ("SuperSecret!99", "neon_admin", "ep-cool.neon.tech", "abc123token", "xyz987"):
        assert secret not in cleaned
    assert "sslmode=require" not in cleaned
    assert "channel_binding=require" not in cleaned
    assert "<REDACTED" in cleaned


def test_inspect_live_database_wraps_operational_error_without_leaking_url():
    secret_url = (
        "postgresql+psycopg://alice:TopSecretPw@ep-demo.neon.tech/talentra?sslmode=require"
    )
    conn = _FakeConnection(
        fail_on_query=OperationalError(
            "SELECT 1",
            {},
            Exception(f"could not connect using {secret_url}"),
        )
    )
    with pytest.raises(SchemaInspectionError) as exc_info:
        inspect_live_database(secret_url, engine=_FakeEngine(conn))  # type: ignore[arg-type]

    msg = str(exc_info.value)
    assert "TopSecretPw" not in msg
    assert "ep-demo.neon.tech" not in msg
    assert "alice" not in msg
    assert exc_info.value.__cause__ is None


def test_main_sanitizes_unexpected_errors_to_stderr(monkeypatch, capsys):
    secret_url = "postgresql+psycopg://bob:UltraSecret@ep-x.neon.tech/db?options=secretopt"

    class _DummySettings:
        db_ssl_mode = None

        def normalized_database_url(self, *, direct: bool = False) -> str:
            return secret_url

    monkeypatch.setattr("scripts.inspect_neon_schema.get_settings", lambda: _DummySettings())
    monkeypatch.setattr(
        "scripts.inspect_neon_schema.inspect_live_database",
        lambda _url: (_ for _ in ()).throw(
            RuntimeError(f"boom {secret_url} password=UltraSecret")
        ),
    )

    rc = main()
    captured = capsys.readouterr()
    assert rc == 1
    assert "UltraSecret" not in captured.err
    assert "secretopt" not in captured.err
    assert "ep-x.neon.tech" not in captured.err
    assert captured.out == ""


# --- Type normalization & reference SQL parser ---


def test_normalize_type_aliases():
    assert normalize_type("character varying(150)") == "varchar(150)"
    assert normalize_type("TIMESTAMP WITH TIME ZONE") == "timestamptz"
    assert normalize_type("int8") == "bigint"
    assert normalize_type("character(2)") == "char(2)"
    assert normalize_type("numeric(14, 2)") == "numeric(14,2)"
    assert normalize_type("vector(768)") == "vector(768)"


def test_reference_sql_has_zero_unparsed_clauses_and_flags_duplicate_fks():
    ref = parse_reference_sql(REFERENCE_SQL_PATH)
    assert len(ref["schemas"]) == 14
    assert len(ref["tables"]) == 119
    assert len(ref["indexes"]) == 21
    assert ref["not_compared"]["unparsed_table_clauses"] == []
    assert ref["not_compared"]["unparsed_indexes"] == []
    assert ref["not_compared"]["unparsed_statements"] == []
    assert len(ref["not_compared"]["exclude_constraints"]) == 2
    assert len(ref["not_compared"]["check_constraints"]) > 0
    dup_tables = {item["table"] for item in ref["duplicate_fk_signatures"]}
    assert "identity.user_account" in dup_tables


# --- Drift comparison ---


def test_compute_drift_clean_match_ignores_unparsed_check_constraints(tmp_path: Path):
    ref, live = _sample_matching_pair(tmp_path)
    report = compute_drift(ref, live)

    assert report["summary"]["has_confirmed_drift"] is False
    assert all(v == 0 for v in report["summary"]["confirmed_drift_counts"].values())
    # CHECK constraint is tracked under not_compared, NEVER confirmed_drift.
    assert report["summary"]["not_compared_counts"]["check_constraints"] == 1
    assert len(report["not_compared"]["check_constraints"]) == 1


def test_compute_drift_detects_columns_pk_fk_unique_and_index_drift(tmp_path: Path):
    ref, live = _sample_matching_pair(tmp_path)

    # Column missing + extra + type mismatch + nullability mismatch
    del live["table_details"]["identity.item"]["columns"]["amount"]
    live["table_details"]["identity.item"]["columns"]["extra_col"] = {
        "type": "text",
        "is_nullable": True,
    }
    live["table_details"]["identity.item"]["columns"]["code"] = {
        "type": "varchar(80)",
        "is_nullable": True,
    }
    # Primary key mismatch
    live["table_details"]["identity.item"]["primary_key"] = ["id", "code"]
    # Extra FK
    live["table_details"]["identity.item"]["foreign_keys"].append(
        {
            "name": "fk_extra",
            "columns": ["code"],
            "ref_table": "master.skill",
            "ref_columns": ["code"],
            "on_delete": "RESTRICT",
            "signature": "(code)->master.skill(code):ON DELETE RESTRICT",
        }
    )
    # Missing unique constraint
    live["table_details"]["identity.item"]["unique_constraints"] = []
    # Index definition mismatch + extra live index
    live["indexes"]["idx_item_code"]["signature"] = "identity.item: UNIQUE btree (code)"
    live["indexes"]["idx_extra"] = {
        "name": "idx_extra",
        "table": "identity.item",
        "is_unique": False,
        "method": "btree",
        "columns_expr": "created_at",
        "predicate": None,
        "signature": "identity.item: btree (created_at)",
    }

    report = compute_drift(ref, live)
    assert report["summary"]["has_confirmed_drift"] is True
    drift = report["confirmed_drift"]
    assert drift["columns"]["missing_in_live"] == [{"table": "identity.item", "column": "amount"}]
    assert drift["columns"]["extra_in_live"] == [{"table": "identity.item", "column": "extra_col"}]
    assert drift["columns"]["type_mismatches"] == [
        {
            "table": "identity.item",
            "column": "code",
            "expected": "varchar(40)",
            "actual": "varchar(80)",
        }
    ]
    assert drift["columns"]["nullability_mismatches"] == [
        {
            "table": "identity.item",
            "column": "code",
            "expected_nullable": False,
            "actual_nullable": True,
        }
    ]
    assert len(drift["primary_keys"]["mismatches"]) == 1
    assert len(drift["foreign_keys"]["extra_in_live"]) == 1
    assert drift["unique_constraints"]["missing_in_live"] == [
        {"table": "identity.item", "columns": ["code"]}
    ]
    assert drift["indexes"]["extra_in_live"] == ["idx_extra"]
    assert len(drift["indexes"]["definition_mismatches"]) == 1


def test_compute_drift_excludes_unparsed_live_indexes_from_confirmed_drift(tmp_path: Path):
    ref, live = _sample_matching_pair(tmp_path)
    del live["indexes"]["idx_item_code"]
    live["unparsed_live_indexes"] = [{"name": "idx_item_code", "table": "identity.item"}]

    report = compute_drift(ref, live)
    assert report["summary"]["has_confirmed_drift"] is False
    assert report["confirmed_drift"]["indexes"]["missing_in_live"] == []
    assert report["not_compared"]["unparsed_live_indexes"] == [
        {"name": "idx_item_code", "table": "identity.item"}
    ]

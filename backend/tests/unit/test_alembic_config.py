"""Tests for Alembic config loading and read-only SQL reference parser."""

from __future__ import annotations

from configparser import ConfigParser
from pathlib import Path

from scripts.inspect_neon_schema import REFERENCE_SQL_PATH, parse_reference_sql

BACKEND_DIR = Path(__file__).resolve().parents[2]


def test_alembic_ini_points_to_database_migrations_and_has_no_secret_url():
    parser = ConfigParser()
    parser.read(BACKEND_DIR / "alembic.ini", encoding="utf-8")
    assert parser.get("alembic", "script_location") == "../database/migrations"
    assert parser.get("alembic", "sqlalchemy.url") == ""


def test_reference_sql_parser_matches_verified_schema_inventory():
    parsed = parse_reference_sql(REFERENCE_SQL_PATH)
    assert len(parsed["schemas"]) == 14
    assert len(parsed["tables"]) == 119
    assert parsed["views"] == ["billing.wallet_balance"]
    assert len(parsed["functions"]) == 4
    assert len(parsed["triggers"]) == 8
    assert parsed["extensions"] == ["btree_gist", "vector"]
    assert parsed["expects_section_14a_audit_columns"] is True

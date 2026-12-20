"""Strictly READ-ONLY Neon/PostgreSQL schema inspection & drift report tool.

Usage (after configuring backend/.env locally):
    cd backend
    python scripts/inspect_neon_schema.py

Safety guarantees:
- Configures SQLAlchemy/Psycopg 3 with `postgresql_readonly=True` (`BEGIN READ ONLY`).
- Verifies `SHOW transaction_read_only` == 'on' on the server before querying catalogs.
- Guards every executed statement with `assert_read_only_sql()` to forbid DDL/DML.
- Performs SELECT queries against pg_catalog / information_schema only, then rolls back.
- Sanitizes all error messages so URLs, passwords, hosts, and query parameters never leak.
- Separates parser/scope limitations (`not_compared`) from `confirmed_drift`.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
REFERENCE_SQL_PATH = REPO_ROOT / "docs" / "reference" / "talentra-001_initial_schema.sql"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.database.base import MANAGED_SCHEMAS  # noqa: E402

_URL_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s'\"\)]+")
_SENSITIVE_KV_PATTERN = re.compile(
    r"(?i)\b(password|passwd|pass|pwd|secret|token|api[_-]?key|apikey|access[_-]?token|"
    r"refresh[_-]?token|dsn|sslpassword|channel_binding)\s*=\s*('(?:''|[^'])*'|\"[^\"]*\"|[^\s,&;)]+)"
)
_QUERY_PARAM_PATTERN = re.compile(r"\?[^\s'\"\)]+")

_FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"(?i)\b(insert|update|delete|merge|create|alter|drop|truncate|grant|revoke|"
    r"comment|vacuum|analyze|reindex|cluster|copy|call|do|lock|refresh|listen|notify|"
    r"prepare|execute|deallocate|discard|reset|savepoint|release|commit|begin)\b"
)
_ALLOWED_FIRST_WORDS = frozenset({"select", "show", "with"})

_TYPE_ALIASES: dict[str, str] = {
    "int8": "bigint",
    "int4": "integer",
    "int": "integer",
    "int2": "smallint",
    "bool": "boolean",
    "character varying": "varchar",
    "character": "char",
    "timestamp with time zone": "timestamptz",
    "timestamp without time zone": "timestamp",
    "time with time zone": "timetz",
    "time without time zone": "time",
    "double precision": "float8",
    "real": "float4",
    "decimal": "numeric",
    "serial": "integer",
    "bigserial": "bigint",
    "smallserial": "smallint",
}

_SECTION_14A_AUDIT_COLS: tuple[tuple[str, str, bool], ...] = (
    ("created_at", "timestamptz", False),
    ("created_by", "bigint", True),
    ("updated_at", "timestamptz", False),
    ("updated_by", "bigint", True),
)


class SchemaInspectionError(RuntimeError):
    """Sanitized inspection error guaranteed not to contain secrets or DSNs."""


# ---------------------------------------------------------------------------
# Error sanitization & read-only SQL guards
# ---------------------------------------------------------------------------


def collect_secret_fragments(*urls: str | None) -> list[str]:
    """Extract raw secret substrings from configured URLs for redaction."""
    fragments: set[str] = set()
    for url in urls:
        if not url:
            continue
        fragments.add(url)
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        if parts.password:
            fragments.add(parts.password)
        if parts.username:
            fragments.add(parts.username)
        if parts.query:
            fragments.add(parts.query)
            for _k, v in parse_qsl(parts.query, keep_blank_values=False):
                if v and len(v) >= 4:
                    fragments.add(v)
    return sorted(fragments, key=len, reverse=True)


def sanitize_error_message(exc: BaseException, secret_values: Sequence[str] = ()) -> str:
    """Scrub URLs, DSN key/value secrets, query strings, and explicit secret values."""
    msg = str(exc) or type(exc).__name__
    for secret in sorted(set(secret_values), key=len, reverse=True):
        if secret:
            msg = msg.replace(secret, "<REDACTED>")
    msg = _URL_PATTERN.sub("<REDACTED_URL>", msg)
    msg = _SENSITIVE_KV_PATTERN.sub(lambda m: f"{m.group(1)}=<REDACTED>", msg)
    msg = _QUERY_PARAM_PATTERN.sub("?<REDACTED_QUERY>", msg)
    # Keep error output concise so driver dumps cannot leak environment details.
    if len(msg) > 500:
        msg = msg[:500] + "...<TRUNCATED>"
    return msg


def _strip_sql_comments_and_strings(sql: str) -> str:
    """Remove SQL comments and single-quoted string literals for safety/parsing checks."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            newline = sql.find("\n", i)
            i = n if newline == -1 else newline + 1
            out.append(" ")
        elif ch == "/" and i + 1 < n and sql[i + 1] == "*":
            end = sql.find("*/", i + 2)
            i = n if end == -1 else end + 2
            out.append(" ")
        elif ch == "'":
            i += 1
            while i < n:
                if sql[i] == "'" and i + 1 < n and sql[i + 1] == "'":
                    i += 2
                elif sql[i] == "'":
                    i += 1
                    break
                else:
                    i += 1
            out.append("''")
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def assert_read_only_sql(sql: str) -> None:
    """Reject any SQL statement that is not a single read-only SELECT/SHOW/WITH query."""
    cleaned = _strip_sql_comments_and_strings(sql).strip()
    if not cleaned:
        raise SchemaInspectionError("Blocked empty SQL statement in read-only inspector")
    # Strip a single trailing semicolon, then reject multi-statement strings.
    without_trailing = cleaned[:-1].strip() if cleaned.endswith(";") else cleaned
    if ";" in without_trailing:
        raise SchemaInspectionError("Blocked multi-statement SQL in read-only inspector")

    first_word_match = re.match(r"^([A-Za-z]+)", without_trailing)
    first_word = first_word_match.group(1).lower() if first_word_match else ""
    if first_word not in _ALLOWED_FIRST_WORDS:
        raise SchemaInspectionError(
            f"Blocked non-read-only SQL statement starting with '{first_word or 'unknown'}'"
        )
    # Allow `SELECT ...` referencing catalog column names like `delete_rule` or `is_updated`
    # while blocking standalone DML/DDL keywords (\bword\b).
    if _FORBIDDEN_SQL_KEYWORDS.search(without_trailing):
        raise SchemaInspectionError("Blocked SQL containing forbidden DDL/DML keyword")


def _exec_readonly(conn: Connection, sql: str, params: dict[str, Any] | None = None):
    """Execute a verified read-only SQL statement."""
    assert_read_only_sql(sql)
    return conn.execute(text(sql), params or {})


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------


def normalize_type(raw_type: str) -> str:
    """Normalize PostgreSQL type aliases and whitespace for reliable comparison."""
    cleaned = re.sub(r"\s+", " ", raw_type.strip().lower())
    # Handle parameterized types such as character varying(150), numeric(14, 2), vector(768).
    m = re.match(r"^([a-z0-9_ ]+?)\s*\(([^)]+)\)$", cleaned)
    if m:
        base = m.group(1).strip()
        args = re.sub(r"\s*,\s*", ",", m.group(2).strip())
        base = _TYPE_ALIASES.get(base, base)
        return f"{base}({args})"
    return _TYPE_ALIASES.get(cleaned, cleaned)


def _normalize_ident(ident: str) -> str:
    ident = ident.strip()
    if len(ident) >= 2 and ident[0] == '"' and ident[-1] == '"':
        return ident[1:-1].replace('""', '"')
    return ident.lower()


def _normalize_expr(expr: str) -> str:
    return re.sub(r"\s+", " ", expr.strip().lower()).replace(" (", "(").replace(" ,", ",")


def _normalize_index_expr(expr: str) -> str:
    """Normalize simple index expressions/predicates conservatively."""
    norm = _normalize_expr(expr)
    norm = re.sub(r"\s*,\s*", ", ", norm)
    # Remove redundant outer parentheses only when the whole expression is wrapped.
    while norm.startswith("(") and norm.endswith(")"):
        depth = 0
        wraps_all = True
        for idx, ch in enumerate(norm):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and idx < len(norm) - 1:
                    wraps_all = False
                    break
        if wraps_all:
            norm = norm[1:-1].strip()
        else:
            break
    return norm


def _split_top_level_commas(body: str) -> list[str]:
    """Split SQL text on commas at parenthesis depth 0, respecting quotes & comments."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if ch == "-" and i + 1 < n and body[i + 1] == "-":
            nl = body.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "'":
            current.append(ch)
            i += 1
            while i < n:
                current.append(body[i])
                if body[i] == "'" and i + 1 < n and body[i + 1] == "'":
                    current.append(body[i + 1])
                    i += 2
                elif body[i] == "'":
                    i += 1
                    break
                else:
                    i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            item = "".join(current).strip()
            if item:
                parts.append(item)
            current = []
            i += 1
            continue
        current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


def _extract_balanced_parens(text_src: str, open_idx: int) -> tuple[str, int] | None:
    """Return (inside_text, closing_index) for a '(' at open_idx."""
    if open_idx >= len(text_src) or text_src[open_idx] != "(":
        return None
    depth = 0
    i = open_idx
    n = len(text_src)
    while i < n:
        ch = text_src[i]
        if ch == "'":
            i += 1
            while i < n:
                if text_src[i] == "'" and i + 1 < n and text_src[i + 1] == "'":
                    i += 2
                elif text_src[i] == "'":
                    i += 1
                    break
                else:
                    i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text_src[open_idx + 1 : i], i
        i += 1
    return None


def _strip_leading_comments(sql: str) -> str:
    s = sql.lstrip()
    while s.startswith("--") or s.startswith("/*"):
        if s.startswith("--"):
            nl = s.find("\n")
            s = "" if nl == -1 else s[nl + 1 :].lstrip()
        else:
            end = s.find("*/")
            s = "" if end == -1 else s[end + 2 :].lstrip()
    return s


def _fk_signature(
    columns: Sequence[str],
    ref_table: str,
    ref_columns: Sequence[str],
    on_delete: str,
) -> str:
    cols = ",".join(columns)
    rcols = ",".join(ref_columns)
    return f"({cols})->{ref_table}({rcols}):ON DELETE {on_delete.upper()}"


def _index_signature(
    table: str,
    is_unique: bool,
    method: str,
    columns_expr: str,
    predicate: str | None,
) -> str:
    uniq = "UNIQUE " if is_unique else ""
    where = f" WHERE {_normalize_index_expr(predicate)}" if predicate else ""
    return f"{table}: {uniq}{method.lower()} ({_normalize_index_expr(columns_expr)}){where}"


# ---------------------------------------------------------------------------
# Reference SQL parser
# ---------------------------------------------------------------------------


def _parse_table_body(
    fq_table: str,
    body: str,
    unparsed: dict[str, list[Any]],
) -> dict[str, Any]:
    columns: dict[str, dict[str, Any]] = {}
    primary_key: list[str] = []
    foreign_keys: list[dict[str, Any]] = []
    unique_constraints: list[list[str]] = []

    for raw_clause in _split_top_level_commas(body):
        clause = _strip_leading_comments(raw_clause).strip()
        if not clause:
            continue
        upper = clause.upper()

        # Table-level CONSTRAINT ...
        named_match = re.match(r"(?is)^CONSTRAINT\s+(\w+)\s+(.*)$", clause)
        constraint_name: str | None = None
        if named_match:
            constraint_name = _normalize_ident(named_match.group(1))
            clause = named_match.group(2).strip()
            upper = clause.upper()

        if upper.startswith("CHECK"):
            unparsed["check_constraints"].append({"table": fq_table, "definition": clause})
            continue
        if upper.startswith("EXCLUDE"):
            unparsed["exclude_constraints"].append({"table": fq_table, "definition": clause})
            continue
        if upper.startswith("PRIMARY KEY"):
            m = re.match(r"(?is)^PRIMARY\s+KEY\s*\(([^)]+)\)", clause)
            if m:
                primary_key = [_normalize_ident(c) for c in m.group(1).split(",") if c.strip()]
            else:
                unparsed["unparsed_table_clauses"].append({"table": fq_table, "clause": clause})
            continue
        if upper.startswith("UNIQUE"):
            m = re.match(r"(?is)^UNIQUE\s*(NULLS\s+NOT\s+DISTINCT\s*)?\(([^)]+)\)", clause)
            if m:
                cols = [_normalize_ident(c) for c in m.group(2).split(",") if c.strip()]
                unique_constraints.append(cols)
                if m.group(1):
                    unparsed["unparsed_table_clauses"].append(
                        {"table": fq_table, "clause": f"NULLS NOT DISTINCT on {cols}"}
                    )
            else:
                unparsed["unparsed_table_clauses"].append({"table": fq_table, "clause": clause})
            continue
        if upper.startswith("FOREIGN KEY"):
            fk_m = re.match(
                r"(?is)^FOREIGN\s+KEY\s*\(([^)]+)\)\s+REFERENCES\s+([a-zA-Z0-9_.]+)\s*\(([^)]+)\)"
                r"(?:\s+ON\s+DELETE\s+(NO ACTION|RESTRICT|CASCADE|SET NULL|SET DEFAULT))?",
                clause,
            )
            if fk_m:
                cols = [_normalize_ident(c) for c in fk_m.group(1).split(",") if c.strip()]
                ref_table = _normalize_ident(fk_m.group(2))
                ref_cols = [_normalize_ident(c) for c in fk_m.group(3).split(",") if c.strip()]
                on_delete = (fk_m.group(4) or "NO ACTION").upper()
                foreign_keys.append(
                    {
                        "name": constraint_name,
                        "columns": cols,
                        "ref_table": ref_table,
                        "ref_columns": ref_cols,
                        "on_delete": on_delete,
                        "signature": _fk_signature(cols, ref_table, ref_cols, on_delete),
                    }
                )
            else:
                unparsed["unparsed_table_clauses"].append({"table": fq_table, "clause": clause})
            continue

        # Column definition: <col_name> <type>[ (args) ] <constraints...>
        col_m = re.match(
            r"(?is)^([a-zA-Z_][a-zA-Z0-9_]*)\s+"
            r"(timestamp(?:\s+with(?:out)?\s+time\s+zone)?|"
            r"time(?:\s+with(?:out)?\s+time\s+zone)?|"
            r"character\s+varying|double\s+precision|"
            r"[a-zA-Z_][a-zA-Z0-9_]*)"
            r"(\s*\([^)]+\))?(.*)$",
            clause,
        )
        if not col_m:
            unparsed["unparsed_table_clauses"].append({"table": fq_table, "clause": clause})
            continue

        col_name = _normalize_ident(col_m.group(1))
        raw_type = col_m.group(2) + (col_m.group(3) or "")
        rest = col_m.group(4) or ""
        rest_upper = rest.upper()

        is_pk = "PRIMARY KEY" in rest_upper
        is_identity = "GENERATED ALWAYS AS IDENTITY" in rest_upper
        is_nullable = not ("NOT NULL" in rest_upper or is_pk or is_identity)

        columns[col_name] = {
            "type": normalize_type(raw_type),
            "is_nullable": is_nullable,
        }
        if is_pk:
            primary_key.append(col_name)
        if re.search(r"(?i)\bUNIQUE\b", rest) and not is_pk:
            unique_constraints.append([col_name])

        ref_m = re.search(
            r"(?is)\bREFERENCES\s+([a-zA-Z0-9_.]+)\s*\(([^)]+)\)"
            r"(?:\s+ON\s+DELETE\s+(NO ACTION|RESTRICT|CASCADE|SET NULL|SET DEFAULT))?",
            rest,
        )
        if ref_m:
            ref_table = _normalize_ident(ref_m.group(1))
            ref_cols = [_normalize_ident(c) for c in ref_m.group(2).split(",") if c.strip()]
            on_delete = (ref_m.group(3) or "NO ACTION").upper()
            foreign_keys.append(
                {
                    "name": None,
                    "columns": [col_name],
                    "ref_table": ref_table,
                    "ref_columns": ref_cols,
                    "on_delete": on_delete,
                    "signature": _fk_signature([col_name], ref_table, ref_cols, on_delete),
                }
            )

        chk_pos = re.search(r"(?i)\bCHECK\s*\(", rest)
        if chk_pos:
            extracted = _extract_balanced_parens(rest, chk_pos.end() - 1)
            if extracted:
                unparsed["check_constraints"].append(
                    {"table": fq_table, "definition": f"CHECK ({extracted[0]})"}
                )

    return {
        "columns": columns,
        "primary_key": primary_key,
        "foreign_keys": foreign_keys,
        "unique_constraints": unique_constraints,
    }


def _find_duplicate_fk_signatures(
    tables_meta: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    duplicates: list[dict[str, Any]] = []
    for fq_table, meta in sorted(tables_meta.items()):
        by_sig: dict[str, list[str | None]] = defaultdict(list)
        for fk in meta["foreign_keys"]:
            by_sig[fk["signature"]].append(fk.get("name"))
        for sig, names in sorted(by_sig.items()):
            if len(names) > 1:
                duplicates.append({"table": fq_table, "signature": sig, "constraint_names": names})
    return duplicates


def _apply_section_14a_audit_columns(tables_meta: dict[str, dict[str, Any]]) -> None:
    """Deterministically apply Section 14A DO $$ audit columns and FKs to all tables."""
    for fq_table, meta in tables_meta.items():
        table_name = fq_table.split(".", 1)[1]
        for col_name, col_type, is_nullable in _SECTION_14A_AUDIT_COLS:
            meta["columns"].setdefault(
                col_name,
                {"type": col_type, "is_nullable": is_nullable},
            )
        existing_fk_names = {fk.get("name") for fk in meta["foreign_keys"] if fk.get("name")}
        for fk_col in ("created_by", "updated_by"):
            fk_name = f"fk_{table_name}_{fk_col}"
            if fk_name not in existing_fk_names:
                meta["foreign_keys"].append(
                    {
                        "name": fk_name,
                        "columns": [fk_col],
                        "ref_table": "identity.user_account",
                        "ref_columns": ["id"],
                        "on_delete": "SET NULL",
                        "signature": _fk_signature(
                            [fk_col], "identity.user_account", ["id"], "SET NULL"
                        ),
                    }
                )


def parse_reference_sql(sql_path: Path) -> dict[str, Any]:
    """Parse expected object and structural inventory from the reference SQL file."""
    sql = sql_path.read_text(encoding="utf-8")

    unparsed: dict[str, list[Any]] = {
        "check_constraints": [],
        "exclude_constraints": [],
        "unparsed_table_clauses": [],
        "unparsed_indexes": [],
        "unparsed_statements": [],
    }

    extensions = sorted(set(re.findall(r"(?i)CREATE EXTENSION IF NOT EXISTS (\w+);", sql)))
    schemas = sorted(set(re.findall(r"(?i)CREATE SCHEMA IF NOT EXISTS (\w+);", sql)))
    views = sorted(
        {f"{s}.{v}".lower() for s, v in re.findall(r"(?i)CREATE VIEW (\w+)\.(\w+)", sql)}
    )
    functions = sorted(
        {
            f"{s}.{fn}".lower()
            for s, fn in re.findall(r"(?i)CREATE OR REPLACE FUNCTION (\w+)\.(\w+)", sql)
        }
    )
    triggers = sorted(
        {
            f"{tbl.lower()}:{name.lower()}"
            for name, tbl in re.findall(
                r"(?is)CREATE TRIGGER (\w+)\s+.*?ON (\w+\.\w+)", sql
            )
        }
    )

    # Parse CREATE TABLE blocks using balanced parenthesis matching.
    tables_meta: dict[str, dict[str, Any]] = {}
    for m in re.finditer(r"(?is)CREATE\s+TABLE\s+(\w+)\.(\w+)\s*\(", sql):
        fq_table = f"{m.group(1).lower()}.{m.group(2).lower()}"
        extracted = _extract_balanced_parens(sql, m.end() - 1)
        if extracted is None:
            unparsed["unparsed_statements"].append(f"CREATE TABLE {fq_table} (unbalanced parens)")
            continue
        body, _end_idx = extracted
        tables_meta[fq_table] = _parse_table_body(fq_table, body, unparsed)

    # Parse ALTER TABLE ... ADD CONSTRAINT ... FOREIGN KEY ...
    for m in re.finditer(
        r"(?is)ALTER\s+TABLE\s+(\w+)\.(\w+)\s+ADD\s+CONSTRAINT\s+(\w+)\s+"
        r"FOREIGN\s+KEY\s*\(([^)]+)\)\s+REFERENCES\s+(\w+)\.(\w+)\s*\(([^)]+)\)"
        r"(?:\s+ON\s+DELETE\s+(NO ACTION|RESTRICT|CASCADE|SET NULL|SET DEFAULT))?\s*;",
        sql,
    ):
        fq_table = f"{m.group(1).lower()}.{m.group(2).lower()}"
        if fq_table not in tables_meta:
            unparsed["unparsed_statements"].append(f"ALTER TABLE {fq_table} (table not parsed)")
            continue
        cols = [_normalize_ident(c) for c in m.group(4).split(",") if c.strip()]
        ref_table = f"{m.group(5).lower()}.{m.group(6).lower()}"
        ref_cols = [_normalize_ident(c) for c in m.group(7).split(",") if c.strip()]
        on_delete = (m.group(8) or "NO ACTION").upper()
        tables_meta[fq_table]["foreign_keys"].append(
            {
                "name": _normalize_ident(m.group(3)),
                "columns": cols,
                "ref_table": ref_table,
                "ref_columns": ref_cols,
                "on_delete": on_delete,
                "signature": _fk_signature(cols, ref_table, ref_cols, on_delete),
            }
        )

    # Parse explicit CREATE [UNIQUE] INDEX statements.
    indexes: dict[str, dict[str, Any]] = {}
    for m in re.finditer(
        r"(?is)CREATE\s+(UNIQUE\s+)?INDEX\s+(\w+)\s+ON\s+(\w+)\.(\w+)"
        r"(?:\s+USING\s+(\w+))?\s*\(([^;]+?)\)"
        r"(?:\s+WHERE\s+([^;]+?))?\s*;",
        sql,
    ):
        is_unique = bool(m.group(1))
        idx_name = _normalize_ident(m.group(2))
        fq_table = f"{m.group(3).lower()}.{m.group(4).lower()}"
        method = (m.group(5) or "btree").lower()
        cols_expr = m.group(6).strip()
        predicate = m.group(7).strip() if m.group(7) else None
        # Ensure we didn't greedily swallow trailing clauses on malformed expressions.
        if "\nCREATE " in cols_expr.upper():
            unparsed["unparsed_indexes"].append({"name": idx_name, "table": fq_table})
            continue
        sig = _index_signature(fq_table, is_unique, method, cols_expr, predicate)
        indexes[idx_name] = {
            "name": idx_name,
            "table": fq_table,
            "is_unique": is_unique,
            "method": method,
            "columns_expr": _normalize_index_expr(cols_expr),
            "predicate": _normalize_index_expr(predicate) if predicate else None,
            "signature": sig,
        }

    # Check DO $$ blocks: model Section 14A deterministically; record any other DO $$ as unparsed.
    has_section_14a = "ADD COLUMN IF NOT EXISTS created_at" in sql
    if has_section_14a:
        _apply_section_14a_audit_columns(tables_meta)
    do_blocks = re.findall(r"(?is)DO\s*\$\$.*?\$\$\s*;", sql)
    for idx, block in enumerate(do_blocks):
        if "ADD COLUMN IF NOT EXISTS created_at" not in block:
            unparsed["unparsed_statements"].append(f"DO $$ block #{idx + 1} (not modeled)")

    return {
        "extensions": extensions,
        "schemas": schemas,
        "tables": sorted(tables_meta.keys()),
        "views": views,
        "functions": functions,
        "triggers": triggers,
        "table_details": tables_meta,
        "indexes": indexes,
        "duplicate_fk_signatures": _find_duplicate_fk_signatures(tables_meta),
        "expects_section_14a_audit_columns": has_section_14a,
        "not_compared": unparsed,
    }


# ---------------------------------------------------------------------------
# Live PostgreSQL / Neon read-only inspection
# ---------------------------------------------------------------------------


def _build_readonly_engine(direct_url: str) -> Engine:
    """Create a SQLAlchemy Engine enforcing READ ONLY transactions via Psycopg 3."""
    connect_args: dict[str, Any] = {}
    if direct_url.startswith("postgresql+psycopg://"):
        settings = get_settings()
        if settings.db_ssl_mode:
            connect_args["sslmode"] = settings.db_ssl_mode
    return create_engine(
        direct_url,
        pool_pre_ping=True,
        connect_args=connect_args,
        # Psycopg 3 emits `BEGIN READ ONLY` for every transaction on this engine.
        execution_options={"postgresql_readonly": True},
        future=True,
    )


def _extract_index_def_parts(indexdef: str) -> tuple[str, str | None] | None:
    """Extract (key_expr, where_predicate) from pg_get_indexdef() output."""
    m = re.search(r"(?is)\bUSING\s+\w+\s*\(", indexdef)
    if not m:
        return None
    extracted = _extract_balanced_parens(indexdef, m.end() - 1)
    if extracted is None:
        return None
    key_expr, close_idx = extracted
    tail = indexdef[close_idx + 1 :].strip()
    predicate: str | None = None
    where_m = re.match(r"(?is)^WHERE\s+(.+)$", tail)
    if where_m:
        predicate = where_m.group(1).strip()
    return _normalize_index_expr(key_expr), (
        _normalize_index_expr(predicate) if predicate else None
    )


def _collect_live_catalog(conn: Connection, schemas_param: list[str]) -> dict[str, Any]:
    """Read catalog metadata strictly using verified SELECT/SHOW queries."""
    tx_ro = str(_exec_readonly(conn, "SHOW transaction_read_only").scalar_one()).strip().lower()
    if tx_ro != "on":
        raise SchemaInspectionError(
            "Database session is NOT read-only (SHOW transaction_read_only returned "
            f"'{tx_ro}'); aborting inspection."
        )

    pg_version = _exec_readonly(conn, "SHOW server_version").scalar_one()

    extensions = [
        row[0]
        for row in _exec_readonly(conn, "SELECT extname FROM pg_extension ORDER BY extname")
    ]

    schemas = [
        row[0]
        for row in _exec_readonly(
            conn,
            """
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name = ANY(:schemas)
            ORDER BY schema_name
            """,
            {"schemas": schemas_param},
        )
    ]

    tables = [
        f"{row[0]}.{row[1]}"
        for row in _exec_readonly(
            conn,
            """
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_schema = ANY(:schemas)
              AND table_type = 'BASE TABLE'
            ORDER BY table_schema, table_name
            """,
            {"schemas": schemas_param},
        )
    ]

    views = [
        f"{row[0]}.{row[1]}"
        for row in _exec_readonly(
            conn,
            """
            SELECT table_schema, table_name
            FROM information_schema.views
            WHERE table_schema = ANY(:schemas)
            ORDER BY table_schema, table_name
            """,
            {"schemas": schemas_param},
        )
    ]

    functions = [
        f"{row[0]}.{row[1]}"
        for row in _exec_readonly(
            conn,
            """
            SELECT n.nspname, p.proname
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = ANY(:schemas)
            ORDER BY n.nspname, p.proname
            """,
            {"schemas": schemas_param},
        )
    ]

    triggers = sorted(
        {
            f"{row[0]}.{row[1]}:{row[2]}"
            for row in _exec_readonly(
                conn,
                """
                SELECT event_object_schema, event_object_table, trigger_name
                FROM information_schema.triggers
                WHERE event_object_schema = ANY(:schemas)
                """,
                {"schemas": schemas_param},
            )
        }
    )

    # Detailed column catalog (type + nullability via format_type for exact length/vector dims)
    table_details: dict[str, dict[str, Any]] = {
        tbl: {
            "columns": {},
            "primary_key": [],
            "foreign_keys": [],
            "unique_constraints": [],
        }
        for tbl in tables
    }

    col_rows = _exec_readonly(
        conn,
        """
        SELECT n.nspname, c.relname, a.attname,
               format_type(a.atttypid, a.atttypmod) AS formatted_type,
               NOT a.attnotnull AS is_nullable
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = ANY(:schemas)
          AND c.relkind = 'r'
          AND a.attnum > 0
          AND NOT a.attisdropped
        ORDER BY n.nspname, c.relname, a.attnum
        """,
        {"schemas": schemas_param},
    ).fetchall()

    vector_dims: list[dict[str, str]] = []
    audit_cols_by_table: dict[str, set[str]] = defaultdict(set)
    for schema_name, table_name, col_name, formatted_type, is_nullable in col_rows:
        fq_table = f"{schema_name}.{table_name}"
        if fq_table not in table_details:
            continue
        norm_type = normalize_type(formatted_type)
        table_details[fq_table]["columns"][col_name] = {
            "type": norm_type,
            "is_nullable": bool(is_nullable),
        }
        if col_name in {"created_at", "created_by", "updated_at", "updated_by"}:
            audit_cols_by_table[fq_table].add(col_name)
        if norm_type.startswith("vector"):
            vector_dims.append({"table": fq_table, "column": col_name, "type": norm_type})

    # Constraints: PK, UNIQUE, FK (structural + name)
    pk_rows = _exec_readonly(
        conn,
        """
        SELECT n.nspname, t.relname, c.conname,
               array_agg(a.attname ORDER BY u.ord) AS cols
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = u.attnum
        WHERE n.nspname = ANY(:schemas) AND c.contype = 'p'
        GROUP BY n.nspname, t.relname, c.conname
        """,
        {"schemas": schemas_param},
    ).fetchall()
    for schema_name, table_name, _conname, cols in pk_rows:
        fq_table = f"{schema_name}.{table_name}"
        if fq_table in table_details:
            table_details[fq_table]["primary_key"] = list(cols)

    uq_rows = _exec_readonly(
        conn,
        """
        SELECT n.nspname, t.relname, c.conname,
               array_agg(a.attname ORDER BY u.ord) AS cols
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = u.attnum
        WHERE n.nspname = ANY(:schemas) AND c.contype = 'u'
        GROUP BY n.nspname, t.relname, c.conname
        """,
        {"schemas": schemas_param},
    ).fetchall()
    for schema_name, table_name, _conname, cols in uq_rows:
        fq_table = f"{schema_name}.{table_name}"
        if fq_table in table_details:
            table_details[fq_table]["unique_constraints"].append(list(cols))

    fk_rows = _exec_readonly(
        conn,
        """
        SELECT n.nspname, t.relname, c.conname,
               array_agg(a.attname ORDER BY u.ord) AS cols,
               rn.nspname AS ref_schema, rt.relname AS ref_table,
               array_agg(ra.attname ORDER BY ru.ord) AS ref_cols,
               c.confdeltype
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN pg_class rt ON rt.oid = c.confrelid
        JOIN pg_namespace rn ON rn.oid = rt.relnamespace
        JOIN unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord) ON TRUE
        JOIN unnest(c.confkey) WITH ORDINALITY AS ru(attnum, ord) ON ru.ord = u.ord
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = u.attnum
        JOIN pg_attribute ra ON ra.attrelid = rt.oid AND ra.attnum = ru.attnum
        WHERE n.nspname = ANY(:schemas) AND c.contype = 'f'
        GROUP BY n.nspname, t.relname, c.conname, rn.nspname, rt.relname, c.confdeltype
        ORDER BY n.nspname, t.relname, c.conname
        """,
        {"schemas": schemas_param},
    ).fetchall()

    deltype_map = {
        "a": "NO ACTION",
        "r": "RESTRICT",
        "c": "CASCADE",
        "n": "SET NULL",
        "d": "SET DEFAULT",
    }
    user_account_fks: list[dict[str, str]] = []
    for schema_name, table_name, conname, cols, ref_schema, ref_table, ref_cols, deltype in fk_rows:
        fq_table = f"{schema_name}.{table_name}"
        fq_ref = f"{ref_schema}.{ref_table}"
        on_delete = deltype_map.get(str(deltype), "NO ACTION")
        fk_obj = {
            "name": conname,
            "columns": list(cols),
            "ref_table": fq_ref,
            "ref_columns": list(ref_cols),
            "on_delete": on_delete,
            "signature": _fk_signature(list(cols), fq_ref, list(ref_cols), on_delete),
        }
        if fq_table in table_details:
            table_details[fq_table]["foreign_keys"].append(fk_obj)
        if fq_table == "identity.user_account":
            user_account_fks.append({"name": conname, "signature": fk_obj["signature"]})

    # Explicit indexes only (exclude constraint-backing PK/UNIQUE/EXCLUDE indexes).
    idx_rows = _exec_readonly(
        conn,
        """
        SELECT n.nspname, t.relname, i.relname AS index_name,
               ix.indisunique, am.amname, pg_get_indexdef(i.oid) AS indexdef
        FROM pg_index ix
        JOIN pg_class i ON i.oid = ix.indexrelid
        JOIN pg_class t ON t.oid = ix.indrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN pg_am am ON am.oid = i.relam
        WHERE n.nspname = ANY(:schemas)
          AND t.relkind = 'r'
          AND NOT EXISTS (
              SELECT 1 FROM pg_constraint c WHERE c.conindid = ix.indexrelid
          )
        ORDER BY n.nspname, t.relname, i.relname
        """,
        {"schemas": schemas_param},
    ).fetchall()

    indexes: dict[str, dict[str, Any]] = {}
    unparsed_live_indexes: list[dict[str, str]] = []
    for schema_name, table_name, idx_name, is_unique, method, indexdef in idx_rows:
        fq_table = f"{schema_name}.{table_name}"
        parts = _extract_index_def_parts(indexdef)
        if parts is None:
            unparsed_live_indexes.append({"name": idx_name, "table": fq_table})
            continue
        cols_expr, predicate = parts
        indexes[idx_name] = {
            "name": idx_name,
            "table": fq_table,
            "is_unique": bool(is_unique),
            "method": str(method).lower(),
            "columns_expr": cols_expr,
            "predicate": predicate,
            "signature": _index_signature(fq_table, bool(is_unique), method, cols_expr, predicate),
        }

    rls_tables = [
        f"{row[0]}.{row[1]}"
        for row in _exec_readonly(
            conn,
            """
            SELECT n.nspname, c.relname
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = ANY(:schemas)
              AND c.relkind = 'r'
              AND c.relrowsecurity = TRUE
            ORDER BY n.nspname, c.relname
            """,
            {"schemas": schemas_param},
        )
    ]

    alembic_version_exists = bool(
        _exec_readonly(
            conn,
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'alembic_version'
            )
            """,
        ).scalar_one()
    )

    tables_missing_audit_cols = sorted(
        tbl
        for tbl in tables
        if not {"created_at", "created_by", "updated_at", "updated_by"}.issubset(
            audit_cols_by_table.get(tbl, set())
        )
    )

    return {
        "read_only_verified": True,
        "server_version": str(pg_version),
        "extensions": extensions,
        "schemas": schemas,
        "tables": tables,
        "views": views,
        "functions": functions,
        "triggers": triggers,
        "table_details": table_details,
        "indexes": indexes,
        "unparsed_live_indexes": unparsed_live_indexes,
        "tables_missing_section_14a_audit_columns": tables_missing_audit_cols,
        "rls_enabled_tables": rls_tables,
        "vector_columns": vector_dims,
        "identity_user_account_fks": user_account_fks,
        "duplicate_fk_signatures": _find_duplicate_fk_signatures(table_details),
        "alembic_version_table_exists": alembic_version_exists,
    }


def inspect_live_database(direct_url: str, *, engine: Engine | None = None) -> dict[str, Any]:
    """Connect in strictly READ ONLY mode and return catalog metadata.

    Accepts an optional injected `engine` for mocked unit testing without Neon access.
    """
    settings = get_settings()
    secret_values = collect_secret_fragments(
        direct_url,
        settings.normalized_database_url(direct=False),
        settings.normalized_database_url(direct=True),
    )
    owns_engine = engine is None
    db_engine = engine or _build_readonly_engine(direct_url)
    schemas_param = list(MANAGED_SCHEMAS)

    try:
        with db_engine.connect() as conn:
            try:
                return _collect_live_catalog(conn, schemas_param)
            finally:
                # Always roll back; inspection never commits state.
                conn.rollback()
    except SchemaInspectionError:
        raise
    except Exception as exc:
        sanitized = sanitize_error_message(exc, secret_values)
        raise SchemaInspectionError(
            f"Database inspection failed ({type(exc).__name__}): {sanitized}"
        ) from None
    finally:
        if owns_engine:
            db_engine.dispose()


# ---------------------------------------------------------------------------
# Drift comparison
# ---------------------------------------------------------------------------


def compute_drift(reference: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
    """Compare reference SQL inventory vs. live catalog without flagging parser gaps."""

    def _diff_set(key: str) -> dict[str, list[str]]:
        ref_set = set(reference[key])
        live_set = set(live[key])
        return {
            "missing_in_live": sorted(ref_set - live_set),
            "extra_in_live": sorted(live_set - ref_set),
        }

    ext_diff = _diff_set("extensions")
    schema_diff = _diff_set("schemas")
    table_diff = _diff_set("tables")
    view_diff = _diff_set("views")
    func_diff = _diff_set("functions")
    trig_diff = _diff_set("triggers")

    ref_tables = reference.get("table_details", {})
    live_tables = live.get("table_details", {})
    common_tables = sorted(set(ref_tables) & set(live_tables))

    col_missing: list[dict[str, str]] = []
    col_extra: list[dict[str, str]] = []
    col_type_mismatch: list[dict[str, str]] = []
    col_null_mismatch: list[dict[str, Any]] = []
    pk_mismatches: list[dict[str, Any]] = []
    fk_missing: list[dict[str, Any]] = []
    fk_extra: list[dict[str, Any]] = []
    uq_missing: list[dict[str, Any]] = []
    uq_extra: list[dict[str, Any]] = []

    for tbl in common_tables:
        r_meta = ref_tables[tbl]
        l_meta = live_tables[tbl]

        r_cols = r_meta.get("columns", {})
        l_cols = l_meta.get("columns", {})
        for cname in sorted(set(r_cols) - set(l_cols)):
            col_missing.append({"table": tbl, "column": cname})
        for cname in sorted(set(l_cols) - set(r_cols)):
            col_extra.append({"table": tbl, "column": cname})
        for cname in sorted(set(r_cols) & set(l_cols)):
            r_type = normalize_type(r_cols[cname]["type"])
            l_type = normalize_type(l_cols[cname]["type"])
            if r_type != l_type:
                col_type_mismatch.append(
                    {"table": tbl, "column": cname, "expected": r_type, "actual": l_type}
                )
            if bool(r_cols[cname]["is_nullable"]) != bool(l_cols[cname]["is_nullable"]):
                col_null_mismatch.append(
                    {
                        "table": tbl,
                        "column": cname,
                        "expected_nullable": bool(r_cols[cname]["is_nullable"]),
                        "actual_nullable": bool(l_cols[cname]["is_nullable"]),
                    }
                )

        if r_meta.get("primary_key", []) != l_meta.get("primary_key", []):
            pk_mismatches.append(
                {
                    "table": tbl,
                    "expected": r_meta.get("primary_key", []),
                    "actual": l_meta.get("primary_key", []),
                }
            )

        r_fk_sigs = {fk["signature"] for fk in r_meta.get("foreign_keys", [])}
        l_fk_sigs = {fk["signature"] for fk in l_meta.get("foreign_keys", [])}
        for sig in sorted(r_fk_sigs - l_fk_sigs):
            fk_missing.append({"table": tbl, "signature": sig})
        for sig in sorted(l_fk_sigs - r_fk_sigs):
            fk_extra.append({"table": tbl, "signature": sig})

        r_uq_sigs = {tuple(cols) for cols in r_meta.get("unique_constraints", [])}
        l_uq_sigs = {tuple(cols) for cols in l_meta.get("unique_constraints", [])}
        for cols in sorted(r_uq_sigs - l_uq_sigs):
            uq_missing.append({"table": tbl, "columns": list(cols)})
        for cols in sorted(l_uq_sigs - r_uq_sigs):
            uq_extra.append({"table": tbl, "columns": list(cols)})

    # Explicit indexes: compare by name + structural signature.
    ref_indexes = reference.get("indexes", {})
    live_indexes = live.get("indexes", {})
    unparsed_ref_idx_names = {
        item["name"] for item in reference.get("not_compared", {}).get("unparsed_indexes", [])
    }
    unparsed_live_idx_names = {item["name"] for item in live.get("unparsed_live_indexes", [])}
    skipped_idx_names = unparsed_ref_idx_names | unparsed_live_idx_names

    comparable_ref_idx = {k: v for k, v in ref_indexes.items() if k not in skipped_idx_names}
    comparable_live_idx = {k: v for k, v in live_indexes.items() if k not in skipped_idx_names}

    idx_missing = sorted(set(comparable_ref_idx) - set(comparable_live_idx))
    idx_extra = sorted(set(comparable_live_idx) - set(comparable_ref_idx))
    idx_mismatches: list[dict[str, str]] = []
    for name in sorted(set(comparable_ref_idx) & set(comparable_live_idx)):
        r_sig = comparable_ref_idx[name]["signature"]
        l_sig = comparable_live_idx[name]["signature"]
        if r_sig != l_sig:
            idx_mismatches.append({"name": name, "expected": r_sig, "actual": l_sig})

    confirmed_drift = {
        "extensions": ext_diff,
        "schemas": schema_diff,
        "tables": table_diff,
        "views": view_diff,
        "functions": func_diff,
        "triggers": trig_diff,
        "columns": {
            "missing_in_live": col_missing,
            "extra_in_live": col_extra,
            "type_mismatches": col_type_mismatch,
            "nullability_mismatches": col_null_mismatch,
        },
        "primary_keys": {"mismatches": pk_mismatches},
        "foreign_keys": {"missing_in_live": fk_missing, "extra_in_live": fk_extra},
        "unique_constraints": {"missing_in_live": uq_missing, "extra_in_live": uq_extra},
        "indexes": {
            "missing_in_live": idx_missing,
            "extra_in_live": idx_extra,
            "definition_mismatches": idx_mismatches,
        },
    }

    drift_counts = {
        "extensions": len(ext_diff["missing_in_live"]) + len(ext_diff["extra_in_live"]),
        "schemas": len(schema_diff["missing_in_live"]) + len(schema_diff["extra_in_live"]),
        "tables": len(table_diff["missing_in_live"]) + len(table_diff["extra_in_live"]),
        "views": len(view_diff["missing_in_live"]) + len(view_diff["extra_in_live"]),
        "functions": len(func_diff["missing_in_live"]) + len(func_diff["extra_in_live"]),
        "triggers": len(trig_diff["missing_in_live"]) + len(trig_diff["extra_in_live"]),
        "columns": (
            len(col_missing) + len(col_extra) + len(col_type_mismatch) + len(col_null_mismatch)
        ),
        "primary_keys": len(pk_mismatches),
        "foreign_keys": len(fk_missing) + len(fk_extra),
        "unique_constraints": len(uq_missing) + len(uq_extra),
        "indexes": len(idx_missing) + len(idx_extra) + len(idx_mismatches),
    }

    ref_nc = reference.get("not_compared", {})
    not_compared = {
        "note": (
            "Items listed here reflect parser or comparison-scope limitations and are NOT "
            "reported as confirmed schema drift."
        ),
        "check_constraints": ref_nc.get("check_constraints", []),
        "exclude_constraints": ref_nc.get("exclude_constraints", []),
        "unparsed_table_clauses": ref_nc.get("unparsed_table_clauses", []),
        "unparsed_reference_indexes": ref_nc.get("unparsed_indexes", []),
        "unparsed_live_indexes": live.get("unparsed_live_indexes", []),
        "unparsed_statements": ref_nc.get("unparsed_statements", []),
        "body_comparisons_not_performed": [
            "view SQL definitions",
            "function bodies",
            "trigger timing/event/WHEN conditions",
            "column DEFAULT expressions",
            "foreign key ON UPDATE actions",
            "Section 14A dynamic DO $$ body (modeled deterministically for audit columns/FKs)",
        ],
    }

    unparsed_counts = {
        "check_constraints": len(not_compared["check_constraints"]),
        "exclude_constraints": len(not_compared["exclude_constraints"]),
        "unparsed_table_clauses": len(not_compared["unparsed_table_clauses"]),
        "unparsed_reference_indexes": len(not_compared["unparsed_reference_indexes"]),
        "unparsed_live_indexes": len(not_compared["unparsed_live_indexes"]),
        "unparsed_statements": len(not_compared["unparsed_statements"]),
        "body_comparisons_not_performed": len(not_compared["body_comparisons_not_performed"]),
    }

    return {
        "read_only_verified": bool(live.get("read_only_verified", False)),
        "server_version": live.get("server_version"),
        "summary": {
            "has_confirmed_drift": any(v > 0 for v in drift_counts.values()),
            "confirmed_drift_counts": drift_counts,
            "not_compared_counts": unparsed_counts,
        },
        "confirmed_drift": confirmed_drift,
        "not_compared": not_compared,
        "diagnostics": {
            "tables_missing_section_14a_audit_columns": live.get(
                "tables_missing_section_14a_audit_columns", []
            ),
            "rls_enabled_tables": live.get("rls_enabled_tables", []),
            "vector_columns": live.get("vector_columns", []),
            "identity_user_account_fks": live.get("identity_user_account_fks", []),
            "reference_duplicate_fk_signatures": reference.get("duplicate_fk_signatures", []),
            "live_duplicate_fk_signatures": live.get("duplicate_fk_signatures", []),
            "alembic_version_table_exists": bool(live.get("alembic_version_table_exists", False)),
        },
    }


def main() -> int:
    try:
        settings = get_settings()
        direct_url = settings.normalized_database_url(direct=True)
    except Exception as exc:
        print(
            f"ERROR: Configuration error ({type(exc).__name__}): {sanitize_error_message(exc)}",
            file=sys.stderr,
        )
        return 2

    if not direct_url:
        print(
            "ERROR: DIRECT_DATABASE_URL (or DATABASE_URL) is not configured in backend/.env.",
            file=sys.stderr,
        )
        return 2

    if not REFERENCE_SQL_PATH.exists():
        print(f"ERROR: Reference SQL not found at {REFERENCE_SQL_PATH}", file=sys.stderr)
        return 2

    secret_values = collect_secret_fragments(
        direct_url,
        settings.normalized_database_url(direct=False),
    )

    try:
        reference = parse_reference_sql(REFERENCE_SQL_PATH)
        live = inspect_live_database(direct_url)
        report = compute_drift(reference, live)
        report["reference_counts"] = {
            "extensions": len(reference["extensions"]),
            "schemas": len(reference["schemas"]),
            "tables": len(reference["tables"]),
            "views": len(reference["views"]),
            "functions": len(reference["functions"]),
            "triggers": len(reference["triggers"]),
            "indexes": len(reference["indexes"]),
        }
        report["live_counts"] = {
            "extensions": len(live["extensions"]),
            "schemas": len(live["schemas"]),
            "tables": len(live["tables"]),
            "views": len(live["views"]),
            "functions": len(live["functions"]),
            "triggers": len(live["triggers"]),
            "indexes": len(live["indexes"]),
        }
    except SchemaInspectionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(
            f"ERROR: Unexpected failure ({type(exc).__name__}): "
            f"{sanitize_error_message(exc, secret_values)}",
            file=sys.stderr,
        )
        return 1

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


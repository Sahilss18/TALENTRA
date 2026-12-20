"""Tests for Phases G, H & I: contracts, OpenAPI integrity, and Alembic migrations."""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.core.contracts import (
    DefaultOrganisationAccess,
    DefaultSubscriptionBoundary,
    DefaultUserLookup,
)
from app.main import create_app
from app.models.extensions import ExtensionsBase

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_openapi_schema_generates_with_unique_operation_ids_and_member1_routes():
    app = create_app()
    schema = app.openapi()
    paths = schema["paths"]

    expected_paths = {
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/auth/logout",
        "/api/v1/auth/me",
        "/api/v1/auth/change-password",
        "/api/v1/auth/verify-email",
        "/api/v1/auth/resend-verification",
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/reset-password",
        "/api/v1/devices",
        "/api/v1/devices/{device_id}/revoke",
        "/api/v1/admin/dashboard",
        "/api/v1/admin/security-events",
        "/api/v1/admin/login-attempts",
        "/api/v1/admin/sessions",
        "/api/v1/admin/devices",
        "/api/v1/admin/devices/{device_id}/revoke",
        "/api/v1/admin/rbac/permissions",
        "/api/v1/admin/rbac/roles",
        "/api/v1/admin/rbac/users/{user_id}/roles",
        "/api/v1/admin/licences",
        "/api/v1/admin/licences/{licence_id}/usage",
        "/api/v1/admin/licences/{licence_id}/seats",
        "/api/v1/organisations/{org_id}/members",
        "/api/v1/organisations/{org_id}/invitations",
        "/api/v1/organisations/invitations/accept",
        "/api/v1/master-data/lookup-types/{lookup_type_id}",
        "/api/v1/master-data/lookup-values/{lookup_value_id}",
    }
    missing = expected_paths - set(paths.keys())
    assert not missing, f"Missing expected OpenAPI paths: {sorted(missing)}"

    seen_op_ids: set[str] = set()
    for path, methods in paths.items():
        for method, op in methods.items():
            op_id = op.get("operationId")
            assert op_id, f"Missing operationId for {method.upper()} {path}"
            assert op_id not in seen_op_ids, f"Duplicate operationId: {op_id}"
            seen_op_ids.add(op_id)


def test_alembic_revision_chain_single_head():
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "database" / "migrations"))
    script = ScriptDirectory.from_config(cfg)

    heads = script.get_heads()
    assert heads == ["0002_member1_security_and_lifecycle"]
    revs = [r.revision for r in script.walk_revisions()]
    assert revs == ["0002_member1_security_and_lifecycle", "0001_baseline_existing_schema"]


def test_extensions_metadata_is_separate_from_live_base():
    from app.models import Base

    assert len(Base.metadata.tables) == 28
    assert set(ExtensionsBase.metadata.tables.keys()) == {
        "identity.auth_token",
        "identity.organisation_invitation",
        "identity.system_error",
    }


def test_shared_contract_defaults_instantiate():
    assert DefaultUserLookup() is not None
    assert DefaultOrganisationAccess() is not None
    assert DefaultSubscriptionBoundary() is not None

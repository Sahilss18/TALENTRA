"""RBAC-protected administration endpoints (`/api/v1/admin`)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_global_permissions
from app.core.permissions import (
    PERM_AUDIT_READ,
    PERM_DASHBOARD_READ,
    PERM_DEVICE_MANAGE,
    PERM_DEVICE_READ,
    PERM_MASTER_WRITE,
    PERM_SECURITY_EVENT_READ,
    PERM_SESSION_READ,
    PERM_USER_MANAGE,
    PERM_USER_READ,
)
from app.database.session import get_db
from app.models.identity import UserSession
from app.schemas.admin import (
    AdminSessionResponse,
    AdminUserResponse,
    AdminUserStatusUpdateRequest,
    AuditEventResponse,
    DashboardSummaryResponse,
    LoginAttemptResponse,
)
from app.schemas.auth import AuthPrincipal
from app.schemas.common import PageMeta, PageResponse
from app.schemas.licensing import (
    DeviceResponse,
    DeviceRevokeRequest,
    DeviceRevokeResponse,
)
from app.schemas.master import (
    CityCreate,
    CityResponse,
    CityUpdate,
    CountryCreate,
    CountryResponse,
    CountryUpdate,
    IndustryCreate,
    IndustryResponse,
    IndustryUpdate,
    JobRoleCreate,
    JobRoleResponse,
    JobRoleUpdate,
    LanguageCreate,
    LanguageResponse,
    LanguageUpdate,
    LookupTypeCreate,
    LookupTypeResponse,
    LookupTypeUpdate,
    LookupValueCreate,
    LookupValueResponse,
    LookupValueTranslationCreate,
    LookupValueTranslationResponse,
    LookupValueTranslationUpdate,
    LookupValueUpdate,
    QualificationCreate,
    QualificationResponse,
    QualificationUpdate,
    SkillCreate,
    SkillResponse,
    SkillUpdate,
    StateCreate,
    StateResponse,
    StateUpdate,
    UiTranslationCreate,
    UiTranslationResponse,
    UiTranslationUpdate,
)
from app.services import (
    admin_service,
    audit_service,
    dashboard_service,
    licensing_service,
    security_event_service,
)
from app.services import master_data_service as master_svc

router = APIRouter(prefix="/admin", tags=["Administration"])


# --- Dashboard & Security Events ---


@router.get("/dashboard", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    _principal: Annotated[
        AuthPrincipal, Depends(require_global_permissions(PERM_DASHBOARD_READ))
    ],
    db: Annotated[Session, Depends(get_db)],
    recent_limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> DashboardSummaryResponse:
    summary = dashboard_service.get_admin_dashboard_summary(db, recent_limit=recent_limit)
    return DashboardSummaryResponse(
        generated_at=summary["generated_at"],
        users=summary["users"],
        organisations=summary["organisations"],
        sessions=summary["sessions"],
        devices=summary["devices"],
        licences=summary["licences"],
        security=summary["security"],
        recent_security_events=[
            AuditEventResponse.model_validate(e) for e in summary["recent_security_events"]
        ],
        recent_admin_actions=[
            AuditEventResponse.model_validate(e) for e in summary["recent_admin_actions"]
        ],
    )


@router.get("/security-events", response_model=PageResponse[AuditEventResponse])
def list_security_events(
    _principal: Annotated[
        AuthPrincipal, Depends(require_global_permissions(PERM_SECURITY_EVENT_READ))
    ],
    db: Annotated[Session, Depends(get_db)],
    actor_user_id: Annotated[int | None, Query(gt=0)] = None,
    action_prefix: Annotated[str | None, Query(max_length=80)] = None,
    occurred_from: Annotated[datetime | None, Query()] = None,
    occurred_to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[AuditEventResponse]:
    items, total = security_event_service.list_security_events(
        db,
        actor_user_id=actor_user_id,
        action_prefix=action_prefix,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[AuditEventResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.get("/login-attempts", response_model=PageResponse[LoginAttemptResponse])
def list_login_attempts(
    _principal: Annotated[
        AuthPrincipal, Depends(require_global_permissions(PERM_SECURITY_EVENT_READ))
    ],
    db: Annotated[Session, Depends(get_db)],
    user_account_id: Annotated[int | None, Query(gt=0)] = None,
    success: Annotated[bool | None, Query()] = None,
    ip_address: Annotated[str | None, Query(max_length=64)] = None,
    since: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[LoginAttemptResponse]:
    items, total = licensing_service.list_login_attempts(
        db,
        user_account_id=user_account_id,
        success=success,
        ip_address=ip_address,
        since=since,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[LoginAttemptResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


# --- Admin Sessions & Devices ---


@router.get("/sessions", response_model=PageResponse[AdminSessionResponse])
def list_admin_sessions(
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_SESSION_READ))],
    db: Annotated[Session, Depends(get_db)],
    user_account_id: Annotated[int | None, Query(gt=0)] = None,
    active_only: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[AdminSessionResponse]:
    stmt = select(UserSession)
    if user_account_id is not None:
        stmt = stmt.where(UserSession.user_account_id == user_account_id)
    if active_only:
        now = datetime.now(UTC)
        stmt = stmt.where(UserSession.ended_at.is_(None), UserSession.expires_at > now)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    items = list(
        db.execute(
            stmt.order_by(UserSession.last_activity_at.desc(), UserSession.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return PageResponse(
        items=[AdminSessionResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.get("/devices", response_model=PageResponse[DeviceResponse])
def list_admin_devices(
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_DEVICE_READ))],
    db: Annotated[Session, Depends(get_db)],
    user_account_id: Annotated[int | None, Query(gt=0)] = None,
    include_revoked: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[DeviceResponse]:
    items, total = licensing_service.list_devices(
        db,
        user_account_id=user_account_id,
        include_revoked=include_revoked,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[DeviceResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.post("/devices/{device_id}/revoke", response_model=DeviceRevokeResponse)
def revoke_admin_device(
    device_id: int,
    payload: DeviceRevokeRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_DEVICE_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> DeviceRevokeResponse:
    device, sessions_revoked = licensing_service.revoke_device(
        db,
        device_id,
        actor_user_id=principal.user_id,
        reason_code=payload.reason_code,
    )
    return DeviceRevokeResponse(
        device=DeviceResponse.model_validate(device),
        sessions_revoked=sessions_revoked,
    )


# --- Audit Trail (Read-only) ---


@router.get("/audit-events", response_model=PageResponse[AuditEventResponse])
def list_audit_events(
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_AUDIT_READ))],
    db: Annotated[Session, Depends(get_db)],
    actor_user_id: Annotated[int | None, Query(gt=0)] = None,
    action_code: Annotated[str | None, Query(max_length=100)] = None,
    entity_schema: Annotated[str | None, Query(max_length=63)] = None,
    entity_table: Annotated[str | None, Query(max_length=63)] = None,
    entity_id: Annotated[int | None, Query(gt=0)] = None,
    correlation_id: Annotated[UUID | None, Query()] = None,
    occurred_from: Annotated[datetime | None, Query()] = None,
    occurred_to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[AuditEventResponse]:
    items, total = audit_service.list_audit_events(
        db,
        actor_user_id=actor_user_id,
        action_code=action_code,
        entity_schema=entity_schema,
        entity_table=entity_table,
        entity_id=entity_id,
        correlation_id=correlation_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[AuditEventResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


# --- User Lifecycle Administration ---


@router.get("/users", response_model=PageResponse[AdminUserResponse])
def list_users(
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_USER_READ))],
    db: Annotated[Session, Depends(get_db)],
    account_status: Annotated[str | None, Query(max_length=30)] = None,
    include_deleted: Annotated[bool, Query()] = False,
    q: Annotated[str | None, Query(max_length=150)] = None,
    sort_by: Annotated[str, Query()] = "created_at",
    sort_dir: Annotated[Literal["asc", "desc"], Query()] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[AdminUserResponse]:
    items, total = admin_service.list_users(
        db,
        account_status=account_status,
        include_deleted=include_deleted,
        q=q,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[AdminUserResponse.model_validate(i) for i in items],
        meta=PageMeta(total=total, limit=limit, offset=offset),
    )


@router.get("/users/{user_id}", response_model=AdminUserResponse)
def get_user(
    user_id: int,
    _principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_USER_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> AdminUserResponse:
    return AdminUserResponse.model_validate(admin_service.get_user_admin(db, user_id))


@router.patch("/users/{user_id}/status", response_model=AdminUserResponse)
def update_user_status(
    user_id: int,
    payload: AdminUserStatusUpdateRequest,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_USER_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
) -> AdminUserResponse:
    user = admin_service.update_user_status(
        db,
        user_id,
        account_status=payload.account_status,
        actor_user_id=principal.user_id,
        reason_code=payload.reason_code,
    )
    return AdminUserResponse.model_validate(user)


@router.delete("/users/{user_id}", response_model=AdminUserResponse)
def soft_delete_user(
    user_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_USER_MANAGE))],
    db: Annotated[Session, Depends(get_db)],
    reason_code: Annotated[str | None, Query(min_length=1, max_length=80)] = "admin_soft_delete",
) -> AdminUserResponse:
    user = admin_service.soft_delete_user(
        db,
        user_id,
        actor_user_id=principal.user_id,
        reason_code=reason_code,
    )
    return AdminUserResponse.model_validate(user)


# --- Master Data Administration (RBAC: master:write) ---


@router.post(
    "/master-data/countries",
    response_model=CountryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_country(
    payload: CountryCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> CountryResponse:
    obj = master_svc.create_country(
        db, payload.model_dump(), actor_user_id=principal.user_id
    )
    return CountryResponse.model_validate(obj)


@router.patch("/master-data/countries/{country_id}", response_model=CountryResponse)
def update_country(
    country_id: int,
    payload: CountryUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> CountryResponse:
    obj = master_svc.update_country(
        db,
        country_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return CountryResponse.model_validate(obj)


@router.delete("/master-data/countries/{country_id}", response_model=CountryResponse)
def deactivate_country(
    country_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> CountryResponse:
    return CountryResponse.model_validate(
        master_svc.deactivate_country(db, country_id, actor_user_id=principal.user_id)
    )


@router.post(
    "/master-data/states",
    response_model=StateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_state(
    payload: StateCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> StateResponse:
    obj = master_svc.create_state(db, payload.model_dump(), actor_user_id=principal.user_id)
    return StateResponse.model_validate(obj)


@router.patch("/master-data/states/{state_id}", response_model=StateResponse)
def update_state(
    state_id: int,
    payload: StateUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> StateResponse:
    obj = master_svc.update_state(
        db,
        state_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return StateResponse.model_validate(obj)


@router.delete("/master-data/states/{state_id}", response_model=StateResponse)
def deactivate_state(
    state_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> StateResponse:
    return StateResponse.model_validate(
        master_svc.deactivate_state(db, state_id, actor_user_id=principal.user_id)
    )


@router.post(
    "/master-data/cities",
    response_model=CityResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_city(
    payload: CityCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> CityResponse:
    obj = master_svc.create_city(db, payload.model_dump(), actor_user_id=principal.user_id)
    return CityResponse.model_validate(obj)


@router.patch("/master-data/cities/{city_id}", response_model=CityResponse)
def update_city(
    city_id: int,
    payload: CityUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> CityResponse:
    obj = master_svc.update_city(
        db,
        city_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return CityResponse.model_validate(obj)


@router.delete("/master-data/cities/{city_id}", response_model=CityResponse)
def deactivate_city(
    city_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> CityResponse:
    return CityResponse.model_validate(
        master_svc.deactivate_city(db, city_id, actor_user_id=principal.user_id)
    )


@router.post(
    "/master-data/skills",
    response_model=SkillResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_skill(
    payload: SkillCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> SkillResponse:
    obj = master_svc.create_skill(db, payload.model_dump(), actor_user_id=principal.user_id)
    return SkillResponse.model_validate(obj)


@router.patch("/master-data/skills/{skill_id}", response_model=SkillResponse)
def update_skill(
    skill_id: int,
    payload: SkillUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> SkillResponse:
    obj = master_svc.update_skill(
        db,
        skill_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return SkillResponse.model_validate(obj)


@router.delete("/master-data/skills/{skill_id}", response_model=SkillResponse)
def deactivate_skill(
    skill_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> SkillResponse:
    return SkillResponse.model_validate(
        master_svc.deactivate_skill(db, skill_id, actor_user_id=principal.user_id)
    )


@router.post(
    "/master-data/qualifications",
    response_model=QualificationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_qualification(
    payload: QualificationCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> QualificationResponse:
    obj = master_svc.create_qualification(
        db, payload.model_dump(), actor_user_id=principal.user_id
    )
    return QualificationResponse.model_validate(obj)


@router.patch(
    "/master-data/qualifications/{qualification_id}",
    response_model=QualificationResponse,
)
def update_qualification(
    qualification_id: int,
    payload: QualificationUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> QualificationResponse:
    obj = master_svc.update_qualification(
        db,
        qualification_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return QualificationResponse.model_validate(obj)


@router.delete(
    "/master-data/qualifications/{qualification_id}",
    response_model=QualificationResponse,
)
def deactivate_qualification(
    qualification_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> QualificationResponse:
    return QualificationResponse.model_validate(
        master_svc.deactivate_qualification(
            db, qualification_id, actor_user_id=principal.user_id
        )
    )


@router.post(
    "/master-data/industries",
    response_model=IndustryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_industry(
    payload: IndustryCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryResponse:
    obj = master_svc.create_industry(db, payload.model_dump(), actor_user_id=principal.user_id)
    return IndustryResponse.model_validate(obj)


@router.patch("/master-data/industries/{industry_id}", response_model=IndustryResponse)
def update_industry(
    industry_id: int,
    payload: IndustryUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryResponse:
    obj = master_svc.update_industry(
        db,
        industry_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return IndustryResponse.model_validate(obj)


@router.delete("/master-data/industries/{industry_id}", response_model=IndustryResponse)
def deactivate_industry(
    industry_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryResponse:
    return IndustryResponse.model_validate(
        master_svc.deactivate_industry(db, industry_id, actor_user_id=principal.user_id)
    )


@router.post(
    "/master-data/job-roles",
    response_model=JobRoleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_job_role(
    payload: JobRoleCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> JobRoleResponse:
    obj = master_svc.create_job_role(db, payload.model_dump(), actor_user_id=principal.user_id)
    return JobRoleResponse.model_validate(obj)


@router.patch("/master-data/job-roles/{job_role_id}", response_model=JobRoleResponse)
def update_job_role(
    job_role_id: int,
    payload: JobRoleUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> JobRoleResponse:
    obj = master_svc.update_job_role(
        db,
        job_role_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return JobRoleResponse.model_validate(obj)


@router.delete("/master-data/job-roles/{job_role_id}", response_model=JobRoleResponse)
def deactivate_job_role(
    job_role_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> JobRoleResponse:
    return JobRoleResponse.model_validate(
        master_svc.deactivate_job_role(db, job_role_id, actor_user_id=principal.user_id)
    )


@router.post(
    "/master-data/languages",
    response_model=LanguageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_language(
    payload: LanguageCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LanguageResponse:
    obj = master_svc.create_language(db, payload.model_dump(), actor_user_id=principal.user_id)
    return LanguageResponse.model_validate(obj)


@router.patch("/master-data/languages/{language_id}", response_model=LanguageResponse)
def update_language(
    language_id: int,
    payload: LanguageUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LanguageResponse:
    obj = master_svc.update_language(
        db,
        language_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return LanguageResponse.model_validate(obj)


@router.delete("/master-data/languages/{language_id}", response_model=LanguageResponse)
def deactivate_language(
    language_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LanguageResponse:
    return LanguageResponse.model_validate(
        master_svc.deactivate_language(db, language_id, actor_user_id=principal.user_id)
    )


@router.post(
    "/master-data/lookup-types",
    response_model=LookupTypeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_lookup_type(
    payload: LookupTypeCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LookupTypeResponse:
    obj = master_svc.create_lookup_type(
        db, payload.model_dump(), actor_user_id=principal.user_id
    )
    return LookupTypeResponse.model_validate(obj)


@router.patch("/master-data/lookup-types/{lookup_type_id}", response_model=LookupTypeResponse)
def update_lookup_type(
    lookup_type_id: int,
    payload: LookupTypeUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LookupTypeResponse:
    obj = master_svc.update_lookup_type(
        db,
        lookup_type_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return LookupTypeResponse.model_validate(obj)


@router.delete(
    "/master-data/lookup-types/{lookup_type_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_lookup_type(
    lookup_type_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    master_svc.delete_lookup_type(db, lookup_type_id, actor_user_id=principal.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/master-data/lookup-values",
    response_model=LookupValueResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_lookup_value(
    payload: LookupValueCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LookupValueResponse:
    obj = master_svc.create_lookup_value(
        db, payload.model_dump(), actor_user_id=principal.user_id
    )
    return LookupValueResponse.model_validate(obj)


@router.patch("/master-data/lookup-values/{lookup_value_id}", response_model=LookupValueResponse)
def update_lookup_value(
    lookup_value_id: int,
    payload: LookupValueUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LookupValueResponse:
    obj = master_svc.update_lookup_value(
        db,
        lookup_value_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return LookupValueResponse.model_validate(obj)


@router.delete("/master-data/lookup-values/{lookup_value_id}", response_model=LookupValueResponse)
def deactivate_lookup_value(
    lookup_value_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LookupValueResponse:
    return LookupValueResponse.model_validate(
        master_svc.deactivate_lookup_value(
            db, lookup_value_id, actor_user_id=principal.user_id
        )
    )


@router.post(
    "/master-data/lookup-value-translations",
    response_model=LookupValueTranslationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_lookup_value_translation(
    payload: LookupValueTranslationCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LookupValueTranslationResponse:
    obj = master_svc.create_lookup_value_translation(
        db, payload.model_dump(), actor_user_id=principal.user_id
    )
    return LookupValueTranslationResponse.model_validate(obj)


@router.patch(
    "/master-data/lookup-value-translations/{translation_id}",
    response_model=LookupValueTranslationResponse,
)
def update_lookup_value_translation(
    translation_id: int,
    payload: LookupValueTranslationUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> LookupValueTranslationResponse:
    obj = master_svc.update_lookup_value_translation(
        db,
        translation_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return LookupValueTranslationResponse.model_validate(obj)


@router.delete(
    "/master-data/lookup-value-translations/{translation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_lookup_value_translation(
    translation_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    master_svc.delete_lookup_value_translation(
        db, translation_id, actor_user_id=principal.user_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/master-data/ui-translations",
    response_model=UiTranslationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_ui_translation(
    payload: UiTranslationCreate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> UiTranslationResponse:
    obj = master_svc.create_ui_translation(
        db, payload.model_dump(), actor_user_id=principal.user_id
    )
    return UiTranslationResponse.model_validate(obj)


@router.patch(
    "/master-data/ui-translations/{translation_id}",
    response_model=UiTranslationResponse,
)
def update_ui_translation(
    translation_id: int,
    payload: UiTranslationUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> UiTranslationResponse:
    obj = master_svc.update_ui_translation(
        db,
        translation_id,
        payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )
    return UiTranslationResponse.model_validate(obj)


@router.delete(
    "/master-data/ui-translations/{translation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_ui_translation(
    translation_id: int,
    principal: Annotated[AuthPrincipal, Depends(require_global_permissions(PERM_MASTER_WRITE))],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    master_svc.delete_ui_translation(db, translation_id, actor_user_id=principal.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

"""Versioned read-only master-data and localization APIs (`/api/v1/master-data`).

Default active listings (`is_active=true`) and single-record historical ID lookups
remain accessible publicly. Requesting deactivated listings (`is_active=false` or
`is_active=null`) requires a global `master:write` administrator permission.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_optional_principal
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.permissions import PERM_MASTER_WRITE
from app.database.session import get_db
from app.schemas.auth import AuthPrincipal
from app.schemas.common import PageMeta, PageResponse
from app.schemas.master import (
    CityResponse,
    CountryResponse,
    IndustryResponse,
    JobRoleResponse,
    LanguageResponse,
    LocalizedLookupValueResponse,
    LookupTypeResponse,
    LookupValueResponse,
    QualificationResponse,
    SkillResponse,
    StateResponse,
    UiTranslationResponse,
)
from app.services import master_data_service as svc
from app.services.rbac_service import has_global_permission

router = APIRouter(prefix="/master-data", tags=["Master Data"])


def _page[T](items: list[T], total: int, limit: int, offset: int) -> PageResponse[T]:
    return PageResponse(items=items, meta=PageMeta(total=total, limit=limit, offset=offset))


def _authorize_inactive_filter(
    is_active: bool | None,
    principal: AuthPrincipal | None,
    db: Session,
) -> None:
    """Restrict listing deactivated master rows to global `master:write` admins."""
    if is_active is True:
        return
    if principal is None:
        raise UnauthorizedError(
            "Authentication required to view inactive master data",
            code="missing_credentials",
        )
    if not has_global_permission(db, principal.user_id, PERM_MASTER_WRITE):
        raise ForbiddenError("Insufficient permissions", code="insufficient_permissions")


# --- Geography ---


@router.get("/countries", response_model=PageResponse[CountryResponse])
def list_countries(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[CountryResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_countries(
        db, q=q, is_active=is_active, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )
    return _page([CountryResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/countries/{country_id}", response_model=CountryResponse)
def get_country(country_id: int, db: Annotated[Session, Depends(get_db)]) -> CountryResponse:
    return CountryResponse.model_validate(svc.get_country(db, country_id))


@router.get("/states", response_model=PageResponse[StateResponse])
def list_states(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    country_id: Annotated[int | None, Query(gt=0)] = None,
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[StateResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_states(
        db, country_id=country_id, q=q, is_active=is_active, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )
    return _page([StateResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/states/{state_id}", response_model=StateResponse)
def get_state(state_id: int, db: Annotated[Session, Depends(get_db)]) -> StateResponse:
    return StateResponse.model_validate(svc.get_state(db, state_id))


@router.get("/cities", response_model=PageResponse[CityResponse])
def list_cities(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    state_id: Annotated[int | None, Query(gt=0)] = None,
    country_id: Annotated[int | None, Query(gt=0)] = None,
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[CityResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_cities(
        db, state_id=state_id, country_id=country_id, q=q, is_active=is_active,
        sort_by=sort_by, sort_dir=sort_dir, limit=limit, offset=offset,
    )
    return _page([CityResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/cities/{city_id}", response_model=CityResponse)
def get_city(city_id: int, db: Annotated[Session, Depends(get_db)]) -> CityResponse:
    return CityResponse.model_validate(svc.get_city(db, city_id))


# --- Taxonomy ---


@router.get("/skills", response_model=PageResponse[SkillResponse])
def list_skills(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    category_code: Annotated[str | None, Query(max_length=50)] = None,
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[SkillResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_skills(
        db, category_code=category_code, q=q, is_active=is_active,
        sort_by=sort_by, sort_dir=sort_dir, limit=limit, offset=offset,
    )
    return _page([SkillResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/skills/{skill_id}", response_model=SkillResponse)
def get_skill(skill_id: int, db: Annotated[Session, Depends(get_db)]) -> SkillResponse:
    return SkillResponse.model_validate(svc.get_skill(db, skill_id))


@router.get("/qualifications", response_model=PageResponse[QualificationResponse])
def list_qualifications(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    level_code: Annotated[str | None, Query(max_length=50)] = None,
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[QualificationResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_qualifications(
        db, level_code=level_code, q=q, is_active=is_active,
        sort_by=sort_by, sort_dir=sort_dir, limit=limit, offset=offset,
    )
    return _page([QualificationResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/qualifications/{qualification_id}", response_model=QualificationResponse)
def get_qualification(
    qualification_id: int, db: Annotated[Session, Depends(get_db)]
) -> QualificationResponse:
    return QualificationResponse.model_validate(svc.get_qualification(db, qualification_id))


@router.get("/industries", response_model=PageResponse[IndustryResponse])
def list_industries(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[IndustryResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_industries(
        db, q=q, is_active=is_active, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )
    return _page([IndustryResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/industries/{industry_id}", response_model=IndustryResponse)
def get_industry(industry_id: int, db: Annotated[Session, Depends(get_db)]) -> IndustryResponse:
    return IndustryResponse.model_validate(svc.get_industry(db, industry_id))


@router.get("/job-roles", response_model=PageResponse[JobRoleResponse])
def list_job_roles(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    industry_id: Annotated[int | None, Query(gt=0)] = None,
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[JobRoleResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_job_roles(
        db, industry_id=industry_id, q=q, is_active=is_active,
        sort_by=sort_by, sort_dir=sort_dir, limit=limit, offset=offset,
    )
    return _page([JobRoleResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/job-roles/{job_role_id}", response_model=JobRoleResponse)
def get_job_role(job_role_id: int, db: Annotated[Session, Depends(get_db)]) -> JobRoleResponse:
    return JobRoleResponse.model_validate(svc.get_job_role(db, job_role_id))


@router.get("/languages", response_model=PageResponse[LanguageResponse])
def list_languages(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    q: Annotated[str | None, Query(max_length=100)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "name",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[LanguageResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_languages(
        db, q=q, is_active=is_active, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )
    return _page([LanguageResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/languages/{language_id}", response_model=LanguageResponse)
def get_language(language_id: int, db: Annotated[Session, Depends(get_db)]) -> LanguageResponse:
    return LanguageResponse.model_validate(svc.get_language(db, language_id))


# --- Lookups & Translations ---


@router.get("/lookup-types", response_model=PageResponse[LookupTypeResponse])
def list_lookup_types(
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=80)] = None,
    sort_by: Annotated[str, Query()] = "code",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[LookupTypeResponse]:
    items, total = svc.list_lookup_types(
        db, q=q, sort_by=sort_by, sort_dir=sort_dir, limit=limit, offset=offset,
    )
    return _page([LookupTypeResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/lookup-types/{lookup_type_id}", response_model=LookupTypeResponse)
def get_lookup_type(
    lookup_type_id: int,
    db: Annotated[Session, Depends(get_db)],
) -> LookupTypeResponse:
    return LookupTypeResponse.model_validate(svc.get_lookup_type(db, lookup_type_id))


@router.get("/lookup-values", response_model=PageResponse[LookupValueResponse])
def list_lookup_values(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    lookup_type_id: Annotated[int | None, Query(gt=0)] = None,
    q: Annotated[str | None, Query(max_length=150)] = None,
    is_active: Annotated[bool | None, Query()] = True,
    sort_by: Annotated[str, Query()] = "sort_order",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[LookupValueResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    items, total = svc.list_lookup_values(
        db, lookup_type_id=lookup_type_id, q=q, is_active=is_active,
        sort_by=sort_by, sort_dir=sort_dir, limit=limit, offset=offset,
    )
    return _page([LookupValueResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/lookup-values/{lookup_value_id}", response_model=LookupValueResponse)
def get_lookup_value(
    lookup_value_id: int,
    db: Annotated[Session, Depends(get_db)],
) -> LookupValueResponse:
    return LookupValueResponse.model_validate(svc.get_lookup_value(db, lookup_value_id))


@router.get(
    "/lookups/{lookup_type_code}",
    response_model=list[LocalizedLookupValueResponse],
)
def get_localized_lookup(
    lookup_type_code: str,
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    lang: Annotated[str | None, Query(max_length=12)] = None,
    default_lang: Annotated[str, Query(max_length=12)] = "en",
    is_active: Annotated[bool | None, Query()] = True,
) -> list[LocalizedLookupValueResponse]:
    _authorize_inactive_filter(is_active, principal, db)
    rows = svc.get_localized_lookup_values(
        db,
        lookup_type_code,
        lang_code=lang,
        default_lang=default_lang,
        is_active=is_active,
    )
    return [LocalizedLookupValueResponse(**row) for row in rows]


@router.get("/ui-translations", response_model=PageResponse[UiTranslationResponse])
def list_ui_translations(
    db: Annotated[Session, Depends(get_db)],
    principal: Annotated[AuthPrincipal | None, Depends(get_optional_principal)],
    language_id: Annotated[int | None, Query(gt=0)] = None,
    prefix: Annotated[str | None, Query(max_length=180)] = None,
    include_inactive_languages: Annotated[bool, Query()] = False,
    sort_by: Annotated[str, Query()] = "translation_key",
    sort_dir: Annotated[svc.SortDir, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageResponse[UiTranslationResponse]:
    if include_inactive_languages:
        _authorize_inactive_filter(False, principal, db)
    items, total = svc.list_ui_translations(
        db,
        language_id=language_id,
        prefix=prefix,
        active_languages_only=not include_inactive_languages,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )
    return _page([UiTranslationResponse.model_validate(i) for i in items], total, limit, offset)


@router.get("/translations/{lang_code}", response_model=dict[str, str])
def get_translations_bundle(
    lang_code: str,
    db: Annotated[Session, Depends(get_db)],
    prefix: Annotated[str | None, Query(max_length=180)] = None,
    default_lang: Annotated[str, Query(max_length=12)] = "en",
) -> dict[str, str]:
    return svc.get_ui_translations_bundle(
        db,
        lang_code=lang_code,
        prefix=prefix,
        default_lang=default_lang,
    )

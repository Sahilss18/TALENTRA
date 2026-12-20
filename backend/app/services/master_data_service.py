"""Master-data and lookup/translation services over all 12 `master.*` tables.

All administrative mutations record an `identity.audit_event` in the same
database transaction so data changes and audit records commit atomically.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.master import (
    City,
    Country,
    Industry,
    JobRole,
    Language,
    LookupType,
    LookupValue,
    LookupValueTranslation,
    Qualification,
    Skill,
    State,
    UiTranslation,
)
from app.services.audit_service import record_audit_event, snapshot_model

SortDir = Literal["asc", "desc"]

_MASTER_SCHEMA = "master"


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_sort(stmt: Any, sort_map: Mapping[str, Any], sort_by: str, sort_dir: SortDir) -> Any:
    if sort_by not in sort_map:
        allowed = ", ".join(sorted(sort_map))
        raise BadRequestError(
            f"Unsupported sort_by '{sort_by}'. Allowed values: {allowed}",
            code="invalid_sort",
        )
    col = sort_map[sort_by]
    return stmt.order_by(col.desc() if sort_dir == "desc" else col.asc(), sort_map["id"].asc())


def _paginate(
    db: Session,
    stmt: Any,
    *,
    sort_map: Mapping[str, Any],
    sort_by: str,
    sort_dir: SortDir,
    limit: int,
    offset: int,
) -> tuple[list[Any], int]:
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.execute(count_stmt).scalar_one())
    ordered = _apply_sort(stmt, sort_map, sort_by, sort_dir)
    items = list(db.execute(ordered.limit(limit).offset(offset)).scalars().all())
    return items, total


def _ensure_exists(
    db: Session,
    model: type[Any],
    obj_id: int,
    label: str,
    *,
    require_active: bool = False,
) -> Any:
    obj = db.get(model, obj_id)
    if obj is None:
        raise BadRequestError(f"Referenced {label} ({obj_id}) does not exist", code="invalid_ref")
    if require_active and hasattr(obj, "is_active") and not obj.is_active:
        raise BadRequestError(
            f"Referenced {label} ({obj_id}) is inactive",
            code="inactive_parent",
        )
    return obj


def _get_or_404(db: Session, model: type[Any], obj_id: int, label: str) -> Any:
    obj = db.get(model, obj_id)
    if obj is None:
        raise NotFoundError(f"{label} not found", code=f"{label.lower()}_not_found")
    return obj


def _commit_with_conflict_handling(db: Session, message: str, code: str = "conflict") -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError(message, code=code) from None


def _create_record(
    db: Session,
    *,
    model: type[Any],
    data: dict[str, Any],
    table_name: str,
    action_code: str,
    snapshot_fields: tuple[str, ...],
    actor_user_id: int,
    conflict_message: str,
) -> Any:
    obj = model(**data, created_by=actor_user_id, updated_by=actor_user_id)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError(conflict_message, code="duplicate_record") from None

    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code=action_code,
        entity_schema=_MASTER_SCHEMA,
        entity_table=table_name,
        entity_id=obj.id,
        after_data=snapshot_model(obj, snapshot_fields),
    )
    _commit_with_conflict_handling(db, conflict_message, code="duplicate_record")
    db.refresh(obj)
    return obj


def _update_record(
    db: Session,
    *,
    obj: Any,
    updates: dict[str, Any],
    table_name: str,
    action_code: str,
    snapshot_fields: tuple[str, ...],
    actor_user_id: int,
    conflict_message: str,
) -> Any:
    changed = {field: value for field, value in updates.items() if getattr(obj, field) != value}
    if not changed:
        return obj

    before = snapshot_model(obj, snapshot_fields)
    for field, value in changed.items():
        setattr(obj, field, value)
    obj.updated_at = datetime.now(UTC)
    obj.updated_by = actor_user_id
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError(conflict_message, code="duplicate_record") from None

    after = snapshot_model(obj, snapshot_fields)
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code=action_code,
        entity_schema=_MASTER_SCHEMA,
        entity_table=table_name,
        entity_id=obj.id,
        before_data=before,
        after_data=after,
    )
    _commit_with_conflict_handling(db, conflict_message, code="duplicate_record")
    db.refresh(obj)
    return obj


def _deactivate_record(
    db: Session,
    *,
    obj: Any,
    table_name: str,
    action_code: str,
    snapshot_fields: tuple[str, ...],
    actor_user_id: int,
) -> Any:
    """Soft-deactivate master rows preserving ON DELETE RESTRICT FK integrity."""
    before = snapshot_model(obj, snapshot_fields)
    obj.is_active = False
    obj.updated_at = datetime.now(UTC)
    obj.updated_by = actor_user_id
    db.flush()

    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code=action_code,
        entity_schema=_MASTER_SCHEMA,
        entity_table=table_name,
        entity_id=obj.id,
        before_data=before,
        after_data=snapshot_model(obj, snapshot_fields),
        reason_code="deactivated",
    )
    db.commit()
    db.refresh(obj)
    return obj


def _hard_delete_record(
    db: Session,
    *,
    obj: Any,
    table_name: str,
    action_code: str,
    snapshot_fields: tuple[str, ...],
    actor_user_id: int,
    restrict_message: str,
) -> None:
    before = snapshot_model(obj, snapshot_fields)
    obj_id = obj.id
    db.delete(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError(restrict_message, code="record_in_use") from None

    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action_code=action_code,
        entity_schema=_MASTER_SCHEMA,
        entity_table=table_name,
        entity_id=obj_id,
        before_data=before,
    )
    _commit_with_conflict_handling(db, restrict_message, code="record_in_use")


# --- Countries ---

_COUNTRY_SORT = {
    "id": Country.id,
    "iso2": Country.iso2,
    "name": Country.name,
    "created_at": Country.created_at,
}
_COUNTRY_FIELDS = ("id", "iso2", "iso3", "name", "is_active")


def list_countries(
    db: Session,
    *,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Country], int]:
    stmt = select(Country)
    if is_active is not None:
        stmt = stmt.where(Country.is_active.is_(is_active))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(Country.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_COUNTRY_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_country(db: Session, country_id: int) -> Country:
    return _get_or_404(db, Country, country_id, "country")


def create_country(db: Session, data: dict[str, Any], *, actor_user_id: int) -> Country:
    return _create_record(
        db, model=Country, data=data, table_name="country",
        action_code="master.country.created", snapshot_fields=_COUNTRY_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Country ISO2/ISO3 already exists",
    )


def update_country(
    db: Session, country_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> Country:
    obj = get_country(db, country_id)
    return _update_record(
        db, obj=obj, updates=updates, table_name="country",
        action_code="master.country.updated", snapshot_fields=_COUNTRY_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Country ISO2/ISO3 already exists",
    )


def deactivate_country(db: Session, country_id: int, *, actor_user_id: int) -> Country:
    obj = get_country(db, country_id)
    return _deactivate_record(
        db, obj=obj, table_name="country",
        action_code="master.country.deactivated", snapshot_fields=_COUNTRY_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- States ---

_STATE_SORT = {
    "id": State.id,
    "name": State.name,
    "country_id": State.country_id,
    "created_at": State.created_at,
}
_STATE_FIELDS = ("id", "country_id", "code", "name", "is_active")


def list_states(
    db: Session,
    *,
    country_id: int | None = None,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[State], int]:
    stmt = select(State)
    if country_id is not None:
        stmt = stmt.where(State.country_id == country_id)
    if is_active is True:
        stmt = stmt.join(Country, Country.id == State.country_id).where(
            State.is_active.is_(True),
            Country.is_active.is_(True),
        )
    elif is_active is False:
        stmt = stmt.where(State.is_active.is_(False))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(State.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_STATE_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_state(db: Session, state_id: int) -> State:
    return _get_or_404(db, State, state_id, "state")


def create_state(db: Session, data: dict[str, Any], *, actor_user_id: int) -> State:
    _ensure_exists(
        db, Country, data["country_id"], "country", require_active=bool(data.get("is_active", True))
    )
    return _create_record(
        db, model=State, data=data, table_name="state",
        action_code="master.state.created", snapshot_fields=_STATE_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="State name already exists in this country",
    )


def update_state(
    db: Session, state_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> State:
    obj = get_state(db, state_id)
    target_active = updates.get("is_active", obj.is_active)
    if "country_id" in updates or (updates.get("is_active") is True and not obj.is_active):
        _ensure_exists(
            db,
            Country,
            updates.get("country_id", obj.country_id),
            "country",
            require_active=bool(target_active),
        )
    return _update_record(
        db, obj=obj, updates=updates, table_name="state",
        action_code="master.state.updated", snapshot_fields=_STATE_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="State name already exists in this country",
    )


def deactivate_state(db: Session, state_id: int, *, actor_user_id: int) -> State:
    obj = get_state(db, state_id)
    return _deactivate_record(
        db, obj=obj, table_name="state",
        action_code="master.state.deactivated", snapshot_fields=_STATE_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- Cities ---

_CITY_SORT = {
    "id": City.id,
    "name": City.name,
    "state_id": City.state_id,
    "created_at": City.created_at,
}
_CITY_FIELDS = (
    "id", "state_id", "name", "latitude", "longitude",
    "source_name", "source_place_ref", "is_active",
)


def list_cities(
    db: Session,
    *,
    state_id: int | None = None,
    country_id: int | None = None,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[City], int]:
    stmt = select(City)
    if country_id is not None or is_active is True:
        stmt = stmt.join(State, State.id == City.state_id)
    if country_id is not None:
        stmt = stmt.where(State.country_id == country_id)
    if state_id is not None:
        stmt = stmt.where(City.state_id == state_id)
    if is_active is True:
        stmt = stmt.join(Country, Country.id == State.country_id).where(
            City.is_active.is_(True),
            State.is_active.is_(True),
            Country.is_active.is_(True),
        )
    elif is_active is False:
        stmt = stmt.where(City.is_active.is_(False))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(City.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_CITY_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_city(db: Session, city_id: int) -> City:
    return _get_or_404(db, City, city_id, "city")


def create_city(db: Session, data: dict[str, Any], *, actor_user_id: int) -> City:
    _ensure_exists(
        db, State, data["state_id"], "state", require_active=bool(data.get("is_active", True))
    )
    return _create_record(
        db, model=City, data=data, table_name="city",
        action_code="master.city.created", snapshot_fields=_CITY_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="City name already exists in this state",
    )


def update_city(
    db: Session, city_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> City:
    obj = get_city(db, city_id)
    target_active = updates.get("is_active", obj.is_active)
    if "state_id" in updates or (updates.get("is_active") is True and not obj.is_active):
        _ensure_exists(
            db,
            State,
            updates.get("state_id", obj.state_id),
            "state",
            require_active=bool(target_active),
        )
    return _update_record(
        db, obj=obj, updates=updates, table_name="city",
        action_code="master.city.updated", snapshot_fields=_CITY_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="City name already exists in this state",
    )


def deactivate_city(db: Session, city_id: int, *, actor_user_id: int) -> City:
    obj = get_city(db, city_id)
    return _deactivate_record(
        db, obj=obj, table_name="city",
        action_code="master.city.deactivated", snapshot_fields=_CITY_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- Skills ---

_SKILL_SORT = {
    "id": Skill.id,
    "code": Skill.code,
    "name": Skill.name,
    "category_code": Skill.category_code,
    "created_at": Skill.created_at,
}
_SKILL_FIELDS = ("id", "code", "name", "category_code", "is_active")


def list_skills(
    db: Session,
    *,
    category_code: str | None = None,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Skill], int]:
    stmt = select(Skill)
    if category_code is not None:
        stmt = stmt.where(Skill.category_code == category_code)
    if is_active is not None:
        stmt = stmt.where(Skill.is_active.is_(is_active))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(Skill.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_SKILL_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_skill(db: Session, skill_id: int) -> Skill:
    return _get_or_404(db, Skill, skill_id, "skill")


def create_skill(db: Session, data: dict[str, Any], *, actor_user_id: int) -> Skill:
    return _create_record(
        db, model=Skill, data=data, table_name="skill",
        action_code="master.skill.created", snapshot_fields=_SKILL_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Skill code already exists",
    )


def update_skill(
    db: Session, skill_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> Skill:
    obj = get_skill(db, skill_id)
    return _update_record(
        db, obj=obj, updates=updates, table_name="skill",
        action_code="master.skill.updated", snapshot_fields=_SKILL_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Skill code already exists",
    )


def deactivate_skill(db: Session, skill_id: int, *, actor_user_id: int) -> Skill:
    obj = get_skill(db, skill_id)
    return _deactivate_record(
        db, obj=obj, table_name="skill",
        action_code="master.skill.deactivated", snapshot_fields=_SKILL_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- Qualifications ---

_QUAL_SORT = {
    "id": Qualification.id,
    "code": Qualification.code,
    "name": Qualification.name,
    "level_code": Qualification.level_code,
    "created_at": Qualification.created_at,
}
_QUAL_FIELDS = ("id", "code", "name", "level_code", "is_active")


def list_qualifications(
    db: Session,
    *,
    level_code: str | None = None,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Qualification], int]:
    stmt = select(Qualification)
    if level_code is not None:
        stmt = stmt.where(Qualification.level_code == level_code)
    if is_active is not None:
        stmt = stmt.where(Qualification.is_active.is_(is_active))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(Qualification.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_QUAL_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_qualification(db: Session, qualification_id: int) -> Qualification:
    return _get_or_404(db, Qualification, qualification_id, "qualification")


def create_qualification(
    db: Session, data: dict[str, Any], *, actor_user_id: int
) -> Qualification:
    return _create_record(
        db, model=Qualification, data=data, table_name="qualification",
        action_code="master.qualification.created", snapshot_fields=_QUAL_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Qualification code already exists",
    )


def update_qualification(
    db: Session, qualification_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> Qualification:
    obj = get_qualification(db, qualification_id)
    return _update_record(
        db, obj=obj, updates=updates, table_name="qualification",
        action_code="master.qualification.updated", snapshot_fields=_QUAL_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Qualification code already exists",
    )


def deactivate_qualification(
    db: Session, qualification_id: int, *, actor_user_id: int
) -> Qualification:
    obj = get_qualification(db, qualification_id)
    return _deactivate_record(
        db, obj=obj, table_name="qualification",
        action_code="master.qualification.deactivated", snapshot_fields=_QUAL_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- Industries ---

_INDUSTRY_SORT = {
    "id": Industry.id,
    "code": Industry.code,
    "name": Industry.name,
    "created_at": Industry.created_at,
}
_INDUSTRY_FIELDS = ("id", "code", "name", "is_active")


def list_industries(
    db: Session,
    *,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Industry], int]:
    stmt = select(Industry)
    if is_active is not None:
        stmt = stmt.where(Industry.is_active.is_(is_active))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(Industry.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_INDUSTRY_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_industry(db: Session, industry_id: int) -> Industry:
    return _get_or_404(db, Industry, industry_id, "industry")


def create_industry(db: Session, data: dict[str, Any], *, actor_user_id: int) -> Industry:
    return _create_record(
        db, model=Industry, data=data, table_name="industry",
        action_code="master.industry.created", snapshot_fields=_INDUSTRY_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Industry code already exists",
    )


def update_industry(
    db: Session, industry_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> Industry:
    obj = get_industry(db, industry_id)
    return _update_record(
        db, obj=obj, updates=updates, table_name="industry",
        action_code="master.industry.updated", snapshot_fields=_INDUSTRY_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Industry code already exists",
    )


def deactivate_industry(db: Session, industry_id: int, *, actor_user_id: int) -> Industry:
    obj = get_industry(db, industry_id)
    return _deactivate_record(
        db, obj=obj, table_name="industry",
        action_code="master.industry.deactivated", snapshot_fields=_INDUSTRY_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- Job Roles ---

_JOB_ROLE_SORT = {
    "id": JobRole.id,
    "code": JobRole.code,
    "name": JobRole.name,
    "industry_id": JobRole.industry_id,
    "created_at": JobRole.created_at,
}
_JOB_ROLE_FIELDS = ("id", "code", "name", "industry_id", "is_active")


def list_job_roles(
    db: Session,
    *,
    industry_id: int | None = None,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[JobRole], int]:
    stmt = select(JobRole)
    if industry_id is not None:
        stmt = stmt.where(JobRole.industry_id == industry_id)
    if is_active is True:
        stmt = stmt.outerjoin(Industry, Industry.id == JobRole.industry_id).where(
            JobRole.is_active.is_(True),
            or_(JobRole.industry_id.is_(None), Industry.is_active.is_(True)),
        )
    elif is_active is False:
        stmt = stmt.where(JobRole.is_active.is_(False))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(JobRole.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_JOB_ROLE_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_job_role(db: Session, job_role_id: int) -> JobRole:
    return _get_or_404(db, JobRole, job_role_id, "job_role")


def create_job_role(db: Session, data: dict[str, Any], *, actor_user_id: int) -> JobRole:
    if data.get("industry_id") is not None:
        _ensure_exists(
            db,
            Industry,
            data["industry_id"],
            "industry",
            require_active=bool(data.get("is_active", True)),
        )
    return _create_record(
        db, model=JobRole, data=data, table_name="job_role",
        action_code="master.job_role.created", snapshot_fields=_JOB_ROLE_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Job role code already exists",
    )


def update_job_role(
    db: Session, job_role_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> JobRole:
    obj = get_job_role(db, job_role_id)
    target_industry_id = updates.get("industry_id", obj.industry_id)
    target_active = updates.get("is_active", obj.is_active)
    if target_industry_id is not None and (
        "industry_id" in updates or (updates.get("is_active") is True and not obj.is_active)
    ):
        _ensure_exists(
            db,
            Industry,
            target_industry_id,
            "industry",
            require_active=bool(target_active),
        )
    return _update_record(
        db, obj=obj, updates=updates, table_name="job_role",
        action_code="master.job_role.updated", snapshot_fields=_JOB_ROLE_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Job role code already exists",
    )


def deactivate_job_role(db: Session, job_role_id: int, *, actor_user_id: int) -> JobRole:
    obj = get_job_role(db, job_role_id)
    return _deactivate_record(
        db, obj=obj, table_name="job_role",
        action_code="master.job_role.deactivated", snapshot_fields=_JOB_ROLE_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- Languages ---

_LANG_SORT = {
    "id": Language.id,
    "code": Language.code,
    "name": Language.name,
    "created_at": Language.created_at,
}
_LANG_FIELDS = ("id", "code", "name", "is_active")


def list_languages(
    db: Session,
    *,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "name",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Language], int]:
    stmt = select(Language)
    if is_active is not None:
        stmt = stmt.where(Language.is_active.is_(is_active))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(Language.name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_LANG_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_language(db: Session, language_id: int) -> Language:
    return _get_or_404(db, Language, language_id, "language")


def create_language(db: Session, data: dict[str, Any], *, actor_user_id: int) -> Language:
    return _create_record(
        db, model=Language, data=data, table_name="language",
        action_code="master.language.created", snapshot_fields=_LANG_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Language code already exists",
    )


def update_language(
    db: Session, language_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> Language:
    obj = get_language(db, language_id)
    return _update_record(
        db, obj=obj, updates=updates, table_name="language",
        action_code="master.language.updated", snapshot_fields=_LANG_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Language code already exists",
    )


def deactivate_language(db: Session, language_id: int, *, actor_user_id: int) -> Language:
    obj = get_language(db, language_id)
    return _deactivate_record(
        db, obj=obj, table_name="language",
        action_code="master.language.deactivated", snapshot_fields=_LANG_FIELDS,
        actor_user_id=actor_user_id,
    )


# --- Lookups & Translations ---

_LOOKUP_TYPE_SORT = {
    "id": LookupType.id,
    "code": LookupType.code,
    "created_at": LookupType.created_at,
}
_LOOKUP_TYPE_FIELDS = ("id", "code", "description")

_LOOKUP_VALUE_SORT = {
    "id": LookupValue.id,
    "code": LookupValue.code,
    "display_name": LookupValue.display_name,
    "sort_order": LookupValue.sort_order,
    "created_at": LookupValue.created_at,
}
_LOOKUP_VALUE_FIELDS = ("id", "lookup_type_id", "code", "display_name", "is_active", "sort_order")

_LV_TRANS_FIELDS = ("id", "lookup_value_id", "language_id", "display_name")
_UI_TRANS_SORT = {
    "id": UiTranslation.id,
    "translation_key": UiTranslation.translation_key,
    "language_id": UiTranslation.language_id,
    "created_at": UiTranslation.created_at,
}
_UI_TRANS_FIELDS = ("id", "translation_key", "language_id", "translated_text")


def list_lookup_types(
    db: Session,
    *,
    q: str | None = None,
    sort_by: str = "code",
    sort_dir: SortDir = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[LookupType], int]:
    stmt = select(LookupType)
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(LookupType.code.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_LOOKUP_TYPE_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_lookup_type(db: Session, lookup_type_id: int) -> LookupType:
    return _get_or_404(db, LookupType, lookup_type_id, "lookup_type")


def create_lookup_type(db: Session, data: dict[str, Any], *, actor_user_id: int) -> LookupType:
    return _create_record(
        db, model=LookupType, data=data, table_name="lookup_type",
        action_code="master.lookup_type.created", snapshot_fields=_LOOKUP_TYPE_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Lookup type code already exists",
    )


def update_lookup_type(
    db: Session, lookup_type_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> LookupType:
    obj = get_lookup_type(db, lookup_type_id)
    return _update_record(
        db, obj=obj, updates=updates, table_name="lookup_type",
        action_code="master.lookup_type.updated", snapshot_fields=_LOOKUP_TYPE_FIELDS,
        actor_user_id=actor_user_id, conflict_message="Lookup type code already exists",
    )


def delete_lookup_type(db: Session, lookup_type_id: int, *, actor_user_id: int) -> None:
    obj = get_lookup_type(db, lookup_type_id)
    _hard_delete_record(
        db, obj=obj, table_name="lookup_type",
        action_code="master.lookup_type.deleted", snapshot_fields=_LOOKUP_TYPE_FIELDS,
        actor_user_id=actor_user_id,
        restrict_message="Cannot delete lookup_type while lookup values reference it",
    )


def list_lookup_values(
    db: Session,
    *,
    lookup_type_id: int | None = None,
    q: str | None = None,
    is_active: bool | None = True,
    sort_by: str = "sort_order",
    sort_dir: SortDir = "asc",
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[LookupValue], int]:
    stmt = select(LookupValue)
    if lookup_type_id is not None:
        stmt = stmt.where(LookupValue.lookup_type_id == lookup_type_id)
    if is_active is not None:
        stmt = stmt.where(LookupValue.is_active.is_(is_active))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(LookupValue.display_name.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_LOOKUP_VALUE_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_lookup_value(db: Session, lookup_value_id: int) -> LookupValue:
    return _get_or_404(db, LookupValue, lookup_value_id, "lookup_value")


def get_localized_lookup_values(
    db: Session,
    lookup_type_code: str,
    *,
    lang_code: str | None = None,
    default_lang: str = "en",
    is_active: bool | None = True,
) -> list[dict[str, Any]]:
    """Return lookup values for a type with requested -> default -> base label fallback."""
    lookup_type = db.execute(
        select(LookupType).where(LookupType.code == lookup_type_code)
    ).scalar_one_or_none()
    if lookup_type is None:
        raise NotFoundError("Lookup type not found", code="lookup_type_not_found")

    stmt = select(LookupValue).where(LookupValue.lookup_type_id == lookup_type.id)
    if is_active is not None:
        stmt = stmt.where(LookupValue.is_active.is_(is_active))
    values = list(
        db.execute(stmt.order_by(LookupValue.sort_order.asc(), LookupValue.id.asc()))
        .scalars()
        .all()
    )
    if not values:
        return []

    req_lang = lang_code.strip().lower() if lang_code else None
    fallback_lang = default_lang.strip().lower()
    lang_codes = {c for c in (req_lang, fallback_lang) if c}

    trans_by_value: dict[int, dict[str, str]] = {}
    if lang_codes:
        rows = db.execute(
            select(
                LookupValueTranslation.lookup_value_id,
                Language.code,
                LookupValueTranslation.display_name,
            )
            .join(Language, Language.id == LookupValueTranslation.language_id)
            .where(
                LookupValueTranslation.lookup_value_id.in_([v.id for v in values]),
                Language.code.in_(lang_codes),
                Language.is_active.is_(True),
            )
        ).all()
        for lv_id, code, label in rows:
            trans_by_value.setdefault(lv_id, {})[code.lower()] = label

    results: list[dict[str, Any]] = []
    for lv in values:
        lv_trans = trans_by_value.get(lv.id, {})
        if req_lang and req_lang in lv_trans:
            label, resolved_lang = lv_trans[req_lang], req_lang
        elif fallback_lang in lv_trans:
            label, resolved_lang = lv_trans[fallback_lang], fallback_lang
        else:
            label, resolved_lang = lv.display_name, None
        results.append(
            {
                "id": lv.id,
                "lookup_type_code": lookup_type.code,
                "code": lv.code,
                "display_name": label,
                "language_code": resolved_lang,
                "is_active": lv.is_active,
                "sort_order": lv.sort_order,
            }
        )
    return results


def create_lookup_value(db: Session, data: dict[str, Any], *, actor_user_id: int) -> LookupValue:
    _ensure_exists(db, LookupType, data["lookup_type_id"], "lookup_type")
    return _create_record(
        db, model=LookupValue, data=data, table_name="lookup_value",
        action_code="master.lookup_value.created", snapshot_fields=_LOOKUP_VALUE_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="Lookup value code already exists for this lookup type",
    )


def update_lookup_value(
    db: Session, lookup_value_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> LookupValue:
    obj = get_lookup_value(db, lookup_value_id)
    if "lookup_type_id" in updates:
        _ensure_exists(db, LookupType, updates["lookup_type_id"], "lookup_type")
    return _update_record(
        db, obj=obj, updates=updates, table_name="lookup_value",
        action_code="master.lookup_value.updated", snapshot_fields=_LOOKUP_VALUE_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="Lookup value code already exists for this lookup type",
    )


def deactivate_lookup_value(
    db: Session, lookup_value_id: int, *, actor_user_id: int
) -> LookupValue:
    obj = get_lookup_value(db, lookup_value_id)
    return _deactivate_record(
        db, obj=obj, table_name="lookup_value",
        action_code="master.lookup_value.deactivated", snapshot_fields=_LOOKUP_VALUE_FIELDS,
        actor_user_id=actor_user_id,
    )


def create_lookup_value_translation(
    db: Session, data: dict[str, Any], *, actor_user_id: int
) -> LookupValueTranslation:
    _ensure_exists(db, LookupValue, data["lookup_value_id"], "lookup_value", require_active=True)
    _ensure_exists(db, Language, data["language_id"], "language", require_active=True)
    return _create_record(
        db, model=LookupValueTranslation, data=data, table_name="lookup_value_translation",
        action_code="master.lookup_value_translation.created",
        snapshot_fields=_LV_TRANS_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="Translation already exists for this lookup value and language",
    )


def update_lookup_value_translation(
    db: Session, translation_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> LookupValueTranslation:
    obj = _get_or_404(db, LookupValueTranslation, translation_id, "lookup_value_translation")
    return _update_record(
        db, obj=obj, updates=updates, table_name="lookup_value_translation",
        action_code="master.lookup_value_translation.updated",
        snapshot_fields=_LV_TRANS_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="Translation already exists for this lookup value and language",
    )


def delete_lookup_value_translation(
    db: Session, translation_id: int, *, actor_user_id: int
) -> None:
    obj = _get_or_404(db, LookupValueTranslation, translation_id, "lookup_value_translation")
    _hard_delete_record(
        db, obj=obj, table_name="lookup_value_translation",
        action_code="master.lookup_value_translation.deleted",
        snapshot_fields=_LV_TRANS_FIELDS,
        actor_user_id=actor_user_id,
        restrict_message="Cannot delete lookup value translation",
    )


def list_ui_translations(
    db: Session,
    *,
    language_id: int | None = None,
    prefix: str | None = None,
    active_languages_only: bool = True,
    sort_by: str = "translation_key",
    sort_dir: SortDir = "asc",
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[UiTranslation], int]:
    stmt = select(UiTranslation)
    if active_languages_only:
        stmt = stmt.join(Language, Language.id == UiTranslation.language_id).where(
            Language.is_active.is_(True)
        )
    if language_id is not None:
        stmt = stmt.where(UiTranslation.language_id == language_id)
    if prefix:
        pattern = f"{_escape_like(prefix.strip())}%"
        stmt = stmt.where(UiTranslation.translation_key.ilike(pattern, escape="\\"))
    return _paginate(
        db, stmt, sort_map=_UI_TRANS_SORT, sort_by=sort_by, sort_dir=sort_dir,
        limit=limit, offset=offset,
    )


def get_ui_translations_bundle(
    db: Session,
    *,
    lang_code: str,
    prefix: str | None = None,
    default_lang: str = "en",
) -> dict[str, str]:
    """Return key->text UI translations with fallback from requested language to default."""
    req = lang_code.strip().lower()
    fallback = default_lang.strip().lower()
    langs = {req, fallback}

    stmt = (
        select(Language.code, UiTranslation.translation_key, UiTranslation.translated_text)
        .join(Language, Language.id == UiTranslation.language_id)
        .where(
            Language.code.in_(langs),
            Language.is_active.is_(True),
        )
    )
    if prefix:
        pattern = f"{_escape_like(prefix.strip())}%"
        stmt = stmt.where(UiTranslation.translation_key.ilike(pattern, escape="\\"))

    bundle: dict[str, str] = {}
    requested_overrides: dict[str, str] = {}
    for code, key, text_val in db.execute(stmt).all():
        lower_code = code.lower()
        if lower_code == fallback:
            bundle[key] = text_val
        if lower_code == req:
            requested_overrides[key] = text_val

    bundle.update(requested_overrides)
    return dict(sorted(bundle.items()))


def create_ui_translation(
    db: Session, data: dict[str, Any], *, actor_user_id: int
) -> UiTranslation:
    _ensure_exists(db, Language, data["language_id"], "language", require_active=True)
    return _create_record(
        db, model=UiTranslation, data=data, table_name="ui_translation",
        action_code="master.ui_translation.created", snapshot_fields=_UI_TRANS_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="UI translation key already exists for this language",
    )


def update_ui_translation(
    db: Session, translation_id: int, updates: dict[str, Any], *, actor_user_id: int
) -> UiTranslation:
    obj = _get_or_404(db, UiTranslation, translation_id, "ui_translation")
    return _update_record(
        db, obj=obj, updates=updates, table_name="ui_translation",
        action_code="master.ui_translation.updated", snapshot_fields=_UI_TRANS_FIELDS,
        actor_user_id=actor_user_id,
        conflict_message="UI translation key already exists for this language",
    )


def delete_ui_translation(db: Session, translation_id: int, *, actor_user_id: int) -> None:
    obj = _get_or_404(db, UiTranslation, translation_id, "ui_translation")
    _hard_delete_record(
        db, obj=obj, table_name="ui_translation",
        action_code="master.ui_translation.deleted", snapshot_fields=_UI_TRANS_FIELDS,
        actor_user_id=actor_user_id,
        restrict_message="Cannot delete UI translation",
    )

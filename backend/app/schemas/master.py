"""Pydantic v2 request and response schemas for all 12 `master.*` tables."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _strip_required(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be blank")
    return cleaned


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _normalize_iso(value: str, length: int) -> str:
    cleaned = value.strip().upper()
    if len(cleaned) != length or not cleaned.isalpha():
        raise ValueError(f"ISO code must be exactly {length} ASCII letters")
    return cleaned


def _normalize_code(value: str) -> str:
    cleaned = _strip_required(value, "code")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("code cannot contain whitespace")
    return cleaned


# --- Country ---


class CountryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    iso2: str = Field(min_length=2, max_length=2)
    iso3: str | None = Field(default=None, min_length=3, max_length=3)
    name: str = Field(min_length=1, max_length=150)
    is_active: bool = True

    @field_validator("iso2")
    @classmethod
    def _val_iso2(cls, v: str) -> str:
        return _normalize_iso(v, 2)

    @field_validator("iso3")
    @classmethod
    def _val_iso3(cls, v: str | None) -> str | None:
        return _normalize_iso(v, 3) if v is not None else None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")


class CountryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    iso2: str | None = Field(default=None, min_length=2, max_length=2)
    iso3: str | None = Field(default=None, min_length=3, max_length=3)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    is_active: bool | None = None

    @field_validator("iso2")
    @classmethod
    def _val_iso2(cls, v: str | None) -> str | None:
        return _normalize_iso(v, 2) if v is not None else None

    @field_validator("iso3")
    @classmethod
    def _val_iso3(cls, v: str | None) -> str | None:
        return _normalize_iso(v, 3) if v is not None else None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None


class CountryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    iso2: str
    iso3: str | None
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- State ---


class StateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country_id: int = Field(gt=0)
    code: str | None = Field(default=None, max_length=20)
    name: str = Field(min_length=1, max_length=150)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")


class StateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country_id: int | None = Field(default=None, gt=0)
    code: str | None = Field(default=None, max_length=20)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None


class StateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    country_id: int
    code: str | None
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- City ---


class CityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=150)
    latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal | None = Field(default=None, ge=Decimal("-180"), le=Decimal("180"))
    source_name: str | None = Field(default=None, max_length=100)
    source_place_ref: str | None = Field(default=None, max_length=255)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")

    @field_validator("source_name", "source_place_ref")
    @classmethod
    def _val_opt(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class CityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal | None = Field(default=None, ge=Decimal("-180"), le=Decimal("180"))
    source_name: str | None = Field(default=None, max_length=100)
    source_place_ref: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None

    @field_validator("source_name", "source_place_ref")
    @classmethod
    def _val_opt(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class CityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    state_id: int
    name: str
    latitude: Decimal | None
    longitude: Decimal | None
    source_name: str | None
    source_place_ref: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- Skill ---


class SkillCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=150)
    category_code: str | None = Field(default=None, max_length=50)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str) -> str:
        return _normalize_code(v)

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")

    @field_validator("category_code")
    @classmethod
    def _val_cat(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class SkillUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=80)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    category_code: str | None = Field(default=None, max_length=50)
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _normalize_code(v) if v is not None else None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None

    @field_validator("category_code")
    @classmethod
    def _val_cat(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class SkillResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    category_code: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- Qualification ---


class QualificationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=150)
    level_code: str | None = Field(default=None, max_length=50)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str) -> str:
        return _normalize_code(v)

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")

    @field_validator("level_code")
    @classmethod
    def _val_level(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class QualificationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=80)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    level_code: str | None = Field(default=None, max_length=50)
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _normalize_code(v) if v is not None else None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None

    @field_validator("level_code")
    @classmethod
    def _val_level(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class QualificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    level_code: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- Industry ---


class IndustryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=150)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str) -> str:
        return _normalize_code(v)

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")


class IndustryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=80)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _normalize_code(v) if v is not None else None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None


class IndustryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- Job Role ---


class JobRoleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=150)
    industry_id: int | None = Field(default=None, gt=0)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str) -> str:
        return _normalize_code(v)

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")


class JobRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=80)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    industry_id: int | None = Field(default=None, gt=0)
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _normalize_code(v) if v is not None else None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None


class JobRoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    industry_id: int | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- Language ---


class LanguageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=12)
    name: str = Field(min_length=1, max_length=100)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str) -> str:
        return _normalize_code(v).lower()

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "name")


class LanguageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=12)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _normalize_code(v).lower() if v is not None else None

    @field_validator("name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "name") if v is not None else None


class LanguageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# --- Lookups & Translations ---


class LookupTypeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str) -> str:
        return _normalize_code(v)

    @field_validator("description")
    @classmethod
    def _val_desc(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class LookupTypeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _normalize_code(v) if v is not None else None

    @field_validator("description")
    @classmethod
    def _val_desc(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class LookupTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class LookupValueCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lookup_type_id: int = Field(gt=0)
    code: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=150)
    is_active: bool = True
    sort_order: int = 0

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str) -> str:
        return _normalize_code(v)

    @field_validator("display_name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "display_name")


class LookupValueUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lookup_type_id: int | None = Field(default=None, gt=0)
    code: str | None = Field(default=None, min_length=1, max_length=80)
    display_name: str | None = Field(default=None, min_length=1, max_length=150)
    is_active: bool | None = None
    sort_order: int | None = None

    @field_validator("code")
    @classmethod
    def _val_code(cls, v: str | None) -> str | None:
        return _normalize_code(v) if v is not None else None

    @field_validator("display_name")
    @classmethod
    def _val_name(cls, v: str | None) -> str | None:
        return _strip_required(v, "display_name") if v is not None else None


class LookupValueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lookup_type_id: int
    code: str
    display_name: str
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class LocalizedLookupValueResponse(BaseModel):
    """Lookup value with translated display_name and fallback indicator."""

    id: int
    lookup_type_code: str
    code: str
    display_name: str
    language_code: str | None
    is_active: bool
    sort_order: int


class LookupValueTranslationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lookup_value_id: int = Field(gt=0)
    language_id: int = Field(gt=0)
    display_name: str = Field(min_length=1, max_length=150)

    @field_validator("display_name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "display_name")


class LookupValueTranslationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=150)

    @field_validator("display_name")
    @classmethod
    def _val_name(cls, v: str) -> str:
        return _strip_required(v, "display_name")


class LookupValueTranslationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lookup_value_id: int
    language_id: int
    display_name: str
    created_at: datetime
    updated_at: datetime


class UiTranslationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    translation_key: str = Field(min_length=1, max_length=180)
    language_id: int = Field(gt=0)
    translated_text: str = Field(min_length=1)

    @field_validator("translation_key", "translated_text")
    @classmethod
    def _val_nonempty(cls, v: str) -> str:
        return _strip_required(v, "value")


class UiTranslationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    translated_text: str = Field(min_length=1)

    @field_validator("translated_text")
    @classmethod
    def _val_nonempty(cls, v: str) -> str:
        return _strip_required(v, "translated_text")


class UiTranslationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    translation_key: str
    language_id: int
    translated_text: str
    created_at: datetime
    updated_at: datetime

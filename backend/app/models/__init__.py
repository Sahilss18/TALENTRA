"""Central ORM model registry.

All Member 1 models (`master`, `identity`, `licensing`) are imported here so
SQLAlchemy mapper configuration and Alembic metadata inspection discover them
reliably without circular imports.

Models for Members 2, 3, and 4 will be registered here in subsequent phases.
"""

from app.database.base import Base
# Member 2 - Candidate profile
from app.models.candidate import CandidateProfile
from app.models.identity import (
    AuditEvent,
    BlockEntry,
    CandidateOrganisationBlock,
    ConsentRecord,
    Credential,
    Permission,
    Role,
    RolePermission,
    UserAccount,
    UserRole,
    UserSession,
)
from app.models.licensing import (
    Licence,
    LoginAttempt,
    RegisteredDevice,
    SeatAllocation,
    SessionRevocation,
)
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

__all__ = [
    "Base",
    # master (12)
    "City",
    "Country",
    "Industry",
    "JobRole",
    "Language",
    "LookupType",
    "LookupValue",
    "LookupValueTranslation",
    "Qualification",
    "Skill",
    "State",
    "UiTranslation",
    # identity (11)
    "AuditEvent",
    "BlockEntry",
    "CandidateOrganisationBlock",
    "ConsentRecord",
    "Credential",
    "Permission",
    "Role",
    "RolePermission",
    "UserAccount",
    "UserRole",
    "UserSession",
    # licensing (5)
    "Licence",
    "LoginAttempt",
    "RegisteredDevice",
    "SeatAllocation",
    "SessionRevocation",
     # candidate profile (1) - Member 2
    "CandidateProfile",
]

"""Domain models for administrative units, offices, and hierarchical user assignments."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import CanonicalRole
from app.models.master_data import _ensure_utc, normalize_master_code


class AdministrativeUnitType(StrEnum):
    """Canonical rural and urban administrative unit types."""

    DISTRICT = "district"
    TALUKA = "taluka"
    GRAM_PANCHAYAT = "gram_panchayat"
    VILLAGE = "village"
    URBAN_LOCAL_BODY = "urban_local_body"
    MUNICIPAL_ZONE = "municipal_zone"
    WARD = "ward"


class OfficeType(StrEnum):
    """Institutional office types linked to administrative units."""

    COLLECTORATE = "collectorate"
    ZILLA_PARISHAD = "zilla_parishad"
    BDO_OFFICE = "bdo_office"
    GRAM_PANCHAYAT_OFFICE = "gram_panchayat_office"
    ULB_HQ = "ulb_hq"
    MUNICIPAL_ZONE_OFFICE = "municipal_zone_office"
    MUNICIPAL_DEPT_OFFICE = "municipal_dept_office"
    DISTRICT_DEPT_OFFICE = "district_dept_office"
    SYSTEM_OFFICE = "system_office"


# Strictly excludes CITIZEN, SYSTEM_ADMIN, and non-human AI_SYSTEM.
ASSIGNABLE_CANONICAL_ROLES: frozenset[CanonicalRole] = frozenset(
    {
        CanonicalRole.LOCAL_OFFICER,
        CanonicalRole.LOCAL_SUPERVISOR,
        CanonicalRole.AUTHORITY_HEAD,
        CanonicalRole.COLLECTOR,
    }
)

ALLOWED_PARENT_UNIT_TYPES: dict[AdministrativeUnitType, frozenset[AdministrativeUnitType]] = {
    AdministrativeUnitType.DISTRICT: frozenset(),
    AdministrativeUnitType.TALUKA: frozenset({AdministrativeUnitType.DISTRICT}),
    AdministrativeUnitType.URBAN_LOCAL_BODY: frozenset({AdministrativeUnitType.DISTRICT}),
    AdministrativeUnitType.GRAM_PANCHAYAT: frozenset({AdministrativeUnitType.TALUKA}),
    # The official file names localities by taluka only, without their gram panchayat.
    AdministrativeUnitType.VILLAGE: frozenset(
        {AdministrativeUnitType.GRAM_PANCHAYAT, AdministrativeUnitType.TALUKA}
    ),
    AdministrativeUnitType.MUNICIPAL_ZONE: frozenset({AdministrativeUnitType.URBAN_LOCAL_BODY}),
    AdministrativeUnitType.WARD: frozenset(
        {AdministrativeUnitType.URBAN_LOCAL_BODY, AdministrativeUnitType.MUNICIPAL_ZONE}
    ),
}


def validate_parent_child_relationship(
    *,
    child_type: AdministrativeUnitType,
    parent_type: AdministrativeUnitType | None,
) -> None:
    """Validate allowed parent-child administrative unit combinations."""
    allowed = ALLOWED_PARENT_UNIT_TYPES[child_type]
    if child_type is AdministrativeUnitType.DISTRICT:
        if parent_type is not None:
            raise ValueError(
                f"Unit type '{child_type.value}' must be a root unit and cannot have a parent."
            )
        return
    if parent_type is None:
        allowed_names = ", ".join(sorted(t.value for t in allowed))
        raise ValueError(
            f"Unit type '{child_type.value}' requires a parent of type: {allowed_names}."
        )
    if parent_type not in allowed:
        allowed_names = ", ".join(sorted(t.value for t in allowed))
        raise ValueError(
            f"Invalid parent-child relationship: '{parent_type.value}' -> '{child_type.value}'. "
            f"Allowed parent types for '{child_type.value}': {allowed_names}."
        )


class AdministrativeUnitRecord(BaseModel):
    """Administrative unit node representing a rural or urban jurisdiction."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    unit_code: str
    name: str = Field(min_length=1, max_length=160)
    unit_type: AdministrativeUnitType
    parent_id: UUID | None = None
    is_active: bool = True
    is_synthetic: bool = False
    source_version: str = Field(min_length=1, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    @field_validator("unit_code")
    @classmethod
    def _validate_unit_code(cls, value: str) -> str:
        return normalize_master_code(value, field_name="unit_code")

    @field_validator("name", "source_version")
    @classmethod
    def _validate_nonempty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("created_at", "updated_at")
    @classmethod
    def _validate_timestamps(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @model_validator(mode="after")
    def _enforce_structural_invariants(self) -> AdministrativeUnitRecord:
        if self.parent_id is not None and self.parent_id == self.id:
            raise ValueError("Administrative unit cannot be its own parent.")
        if self.unit_type is AdministrativeUnitType.DISTRICT and self.parent_id is not None:
            raise ValueError("District unit must be a root unit (parent_id must be None).")
        return self


class OfficeRecord(BaseModel):
    """Office entity attached to an administrative unit and optional department."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    office_code: str
    office_name: str = Field(min_length=1, max_length=180)
    office_type: OfficeType
    administrative_unit_id: UUID
    department_id: UUID | None = None
    is_active: bool = True
    is_synthetic: bool = False
    source_version: str = Field(min_length=1, max_length=64)
    created_at: datetime
    updated_at: datetime

    @field_validator("office_code")
    @classmethod
    def _validate_office_code(cls, value: str) -> str:
        return normalize_master_code(value, field_name="office_code")

    @field_validator("office_name", "source_version")
    @classmethod
    def _validate_nonempty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("created_at", "updated_at")
    @classmethod
    def _validate_timestamps(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class UserAssignmentRecord(BaseModel):
    """Links an existing actor ID to an office, assignable canonical role, and jurisdiction.

    Referential integrity from user_actor_id to a persistent user-account table is
    deferred until database-backed user identity storage is introduced.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    user_actor_id: str = Field(min_length=1, max_length=128)
    canonical_role: CanonicalRole
    designation: str | None = Field(default=None, max_length=120)
    office_id: UUID
    jurisdiction_unit_id: UUID
    is_primary: bool = False
    is_active: bool = True
    effective_from: datetime
    effective_to: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @field_validator("user_actor_id")
    @classmethod
    def _validate_actor_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("user_actor_id cannot be blank.")
        return cleaned

    @field_validator("designation")
    @classmethod
    def _clean_designation(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("canonical_role")
    @classmethod
    def _validate_assignable_role(cls, value: CanonicalRole) -> CanonicalRole:
        if value not in ASSIGNABLE_CANONICAL_ROLES:
            allowed = ", ".join(sorted(r.value for r in ASSIGNABLE_CANONICAL_ROLES))
            raise ValueError(
                f"Role '{value.value}' cannot be assigned in user_assignments. Allowed: {allowed}."
            )
        return value

    @field_validator("effective_from", "created_at", "updated_at")
    @classmethod
    def _validate_required_timestamps(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator("effective_to")
    @classmethod
    def _validate_optional_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _ensure_utc(value)

    @model_validator(mode="after")
    def _enforce_effective_window(self) -> UserAssignmentRecord:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot be earlier than effective_from.")
        return self

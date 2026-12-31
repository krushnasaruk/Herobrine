"""Staff accounts: who may create, reset and end the accounts of the levels below."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from app.api.dependencies import get_container, get_firebase, require_canonical_roles
from app.core.config import STAFF_USERNAME
from app.core.errors import ServiceUnavailableError
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.models.enums import CanonicalRole
from app.models.hierarchy import AdministrativeUnitType
from app.services.firebase_identity import FirebaseIdentity
from app.services.staff_accounts import NewArea, StaffAccountService

router = APIRouter(prefix="/staff/accounts", tags=["staff-accounts"])

Creator = Annotated[
    ActorContext,
    Depends(
        require_canonical_roles(
            CanonicalRole.SYSTEM_ADMIN,
            CanonicalRole.COLLECTOR,
            CanonicalRole.AUTHORITY_HEAD,
            CanonicalRole.LOCAL_SUPERVISOR,
        )
    ),
]

StaffPassword = Annotated[SecretStr, Field(min_length=8, max_length=128)]


class AreaChoice(BaseModel):
    """An area the caller may give, and to which levels."""

    unit_id: UUID
    name: str
    unit_type: AdministrativeUnitType
    parent_id: UUID | None
    roles: list[CanonicalRole]


class AreaParent(BaseModel):
    """Where the caller may add a missing gram panchayat or municipal body."""

    unit_id: UUID
    name: str
    unit_type: AdministrativeUnitType
    adds: Literal["gram_panchayat", "urban_local_body"]


class StaffAccountItem(BaseModel):
    """One account below the caller."""

    username: str
    display_name: str
    canonical_role: CanonicalRole
    department_code: str | None
    area: str | None
    must_change_password: bool
    is_active: bool
    created_by: str
    created_at: datetime


class StaffAccountsResponse(BaseModel):
    """Everything on the Staff accounts page."""

    roles: list[CanonicalRole]
    areas: list[AreaChoice]
    parents: list[AreaParent]
    accounts: list[StaffAccountItem]


class NewAreaRequest(BaseModel):
    """A place that is missing from the list."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["gram_panchayat", "urban_local_body"]
    name: str = Field(min_length=2, max_length=160)
    name_mr: str | None = Field(default=None, max_length=160)
    parent_unit_id: UUID


class StaffAccountCreateRequest(BaseModel):
    """The basic information, then the sign-in."""

    # No stripping for the whole form: a password may start or end with a space.
    model_config = ConfigDict(extra="forbid")

    role: Literal[
        CanonicalRole.COLLECTOR,
        CanonicalRole.AUTHORITY_HEAD,
        CanonicalRole.LOCAL_SUPERVISOR,
        CanonicalRole.LOCAL_OFFICER,
    ]
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)
    ]
    unit_id: UUID | None = None
    new_area: NewAreaRequest | None = None
    department_code: str | None = Field(default=None, max_length=64)
    username: str = Field(pattern=STAFF_USERNAME, min_length=3, max_length=32)
    password: StaffPassword

    @model_validator(mode="after")
    def _one_area(self) -> Self:
        if (self.unit_id is None) == (self.new_area is None):
            raise ValueError("Choose one area, or add one.")
        return self


class StaffPasswordResetRequest(BaseModel):
    """A temporary password."""

    model_config = ConfigDict(extra="forbid")

    password: StaffPassword


def get_staff_accounts(
    request: Request, firebase: Annotated[FirebaseIdentity, Depends(get_firebase)]
) -> StaffAccountService:
    """Provide staff accounts, which exist only on PostgreSQL."""
    container = get_container(request)
    if container.database_manager is None:
        raise ServiceUnavailableError("Staff accounts need PostgreSQL.", code="needs_postgres")
    return StaffAccountService(
        container.database_manager,
        container.hierarchy_repository,
        container.master_data_repository,
        container.authorization_service,
        container.audit_sink,
        container.clock,
        firebase,
        reserved_username=container.settings.system_admin_username,
    )


Accounts = Annotated[StaffAccountService, Depends(get_staff_accounts)]


@router.get("", response_model=StaffAccountsResponse)
async def list_staff_accounts(actor: Creator, accounts: Accounts) -> dict[str, Any]:
    """What the caller can create, and the accounts they look after."""
    return await accounts.overview(actor)


@router.post("", response_model=StaffAccountsResponse, status_code=status.HTTP_201_CREATED)
async def create_staff_account(
    payload: StaffAccountCreateRequest, actor: Creator, accounts: Accounts
) -> dict[str, Any]:
    """Create an account with its posting. The person must choose a new password first."""
    new = payload.new_area
    area = payload.unit_id or (NewArea(**new.model_dump()) if new is not None else None)
    assert area is not None  # noqa: S101
    await accounts.create(
        actor,
        role=payload.role,
        display_name=payload.display_name,
        username=payload.username,
        password=payload.password.get_secret_value(),
        area=area,
        department_code=payload.department_code,
        request_id=request_id_var.get(),
    )
    return await accounts.overview(actor)


@router.post("/{username}/password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_staff_password(
    username: str, payload: StaffPasswordResetRequest, actor: Creator, accounts: Accounts
) -> None:
    """Give a temporary password to someone who lost theirs."""
    await accounts.reset_password(
        actor,
        username=username,
        password=payload.password.get_secret_value(),
        request_id=request_id_var.get(),
    )


@router.post("/{username}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_staff_account(username: str, actor: Creator, accounts: Accounts) -> None:
    """End an account and its posting. Its open cases wait for another officer."""
    await accounts.deactivate(actor, username=username, request_id=request_id_var.get())

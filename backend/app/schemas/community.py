"""Schemas for citizen accounts, the area feed, votes and photos."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.models.enums import ComplaintStatus


def _normalize_phone(raw: str) -> str:
    digits = re.sub(r"[\s-]", "", raw)
    match = re.fullmatch(r"(?:\+?91|0)?([6-9][0-9]{9})", digits)
    if match is None:
        raise ValueError("Enter a 10-digit Indian mobile number.")
    return f"+91{match.group(1)}"


IndianMobile = Annotated[str, Field(max_length=24), AfterValidator(_normalize_phone)]


def _normalize_email(raw: str) -> str:
    email = raw.strip().lower()
    if re.fullmatch(r"[^@\s]{1,64}@[^@\s.]+(\.[^@\s.]+)+", email) is None:
        raise ValueError("Enter a full email address, for example name@example.org.")
    return email


EmailAddress = Annotated[str, Field(max_length=254), AfterValidator(_normalize_email)]


class CitizenLoginName(BaseModel):
    """What a password account signs in with: a phone number or an email address."""

    model_config = ConfigDict(extra="forbid")

    phone: IndianMobile | None = None
    email: EmailAddress | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.phone is None) == (self.email is None):
            raise ValueError("Give a phone number or an email address.")
        return self


class CitizenRegisterRequest(CitizenLoginName):
    """New citizen account."""

    password: str = Field(min_length=8, max_length=128)


class CitizenLoginRequest(CitizenLoginName):
    """Citizen sign-in."""

    password: str = Field(min_length=1, max_length=128)


class CitizenArea(BaseModel):
    """The village or taluka whose feed an account sees."""

    unit_id: UUID
    name: str
    unit_type: str
    parent_name: str | None


class CitizenProfileResponse(BaseModel):
    """The caller's own account."""

    signs_in_with: Literal["phone", "email", "google"]
    phone: str | None
    email: str | None
    area: CitizenArea | None


class SetAreaRequest(BaseModel):
    """Chosen village or taluka."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID


class DetectAreaRequest(BaseModel):
    """Place names that the phone found for its own position. No coordinates are sent."""

    model_config = ConfigDict(extra="forbid")

    places: list[Annotated[str, Field(max_length=120)]] = Field(max_length=6)
    district: str = Field(max_length=120)


class DetectAreaResponse(BaseModel):
    """The stored area that the names mean, or nothing when it is not certain."""

    area: CitizenArea | None


class PublicTextPreviewRequest(BaseModel):
    """Complaint text to check before sending."""

    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=5000)


class PublicTextPreviewResponse(BaseModel):
    """The text exactly as neighbours will read it."""

    description: str


class CommunityPost(BaseModel):
    """A shared complaint as neighbours see it. Holds no reporter, phone, place or complaint ID."""

    post_id: UUID
    category_label: str
    description: str
    area_name: str
    department_name: str | None
    status: ComplaintStatus
    created_at: datetime
    upvotes: int
    downvotes: int
    score: int
    my_vote: Literal[-1, 0, 1]
    is_own: bool
    has_photo: bool
    has_completion_photo: bool = False
    # When the reporter confirmed the fix.
    fixed_at: datetime | None
    fix_yes: int
    fix_no: int
    my_fix_check: bool | None


class AreaSummaryResponse(BaseModel):
    """Numbers for the shared complaints of an area."""

    fixed_this_month: int
    # Middle value over 90 days. Empty when fewer than three were fixed.
    usual_days: int | None
    waiting: int
    new_this_week: int
    fixed_this_week: int


class CommunityFeedResponse(BaseModel):
    """One page of the area feed."""

    items: list[CommunityPost]


class VoteRequest(BaseModel):
    """1 is an upvote, -1 a downvote, 0 removes the vote."""

    model_config = ConfigDict(extra="forbid")

    value: Literal[-1, 0, 1]


class FixCheckRequest(BaseModel):
    """True: it is fixed. False: it is not. Null removes the answer."""

    model_config = ConfigDict(extra="forbid")

    fixed: bool | None


class CommunityComplaintResponse(BaseModel):
    """Receipt for a complaint sent from the app."""

    complaint_id: str
    is_public: bool


class OwnComplaintCommunityResponse(BaseModel):
    """What the reporter sees about sharing and support."""

    is_public: bool
    upvotes: int
    downvotes: int
    has_photo: bool
    fix_yes: int
    fix_no: int


class StaffRankedComplaint(BaseModel):
    """A shared open complaint in the officers' ranking."""

    complaint_id: str
    category_label: str
    description: str
    area_name: str
    department_name: str | None
    status: ComplaintStatus
    created_at: datetime
    upvotes: int
    downvotes: int
    score: int
    photo_flags: int


class StaffRankingResponse(BaseModel):
    """Shared open complaints, most supported first."""

    items: list[StaffRankedComplaint]


class ComplaintPhotoDetails(BaseModel):
    """Where and when the photo was taken, for officers."""

    latitude: float
    longitude: float
    accuracy_m: float
    captured_at: datetime
    received_at: datetime
    is_hidden: bool
    flags: int


class StaffComplaintCommunityResponse(BaseModel):
    """Sharing, votes and photo details of one complaint, for officers."""

    is_public: bool
    upvotes: int
    downvotes: int
    fix_yes: int
    fix_no: int
    photo: ComplaintPhotoDetails | None


class PhotoVisibilityRequest(BaseModel):
    """Hide a photo from neighbours, or show it again."""

    model_config = ConfigDict(extra="forbid")

    hidden: bool


class FieldCase(BaseModel):
    """An open case in the officers' app."""

    complaint_id: str
    category_label: str
    description: str
    area_name: str | None
    status: ComplaintStatus
    created_at: datetime
    due_at: datetime
    upvotes: int
    # Where the citizen took the photo. Empty for complaints without one.
    latitude: float | None
    longitude: float | None
    is_protected: bool
    review_pending: bool


class FieldWorkResponse(BaseModel):
    """Open cases of the caller's department, the earliest deadline first."""

    department_name: str | None
    items: list[FieldCase]

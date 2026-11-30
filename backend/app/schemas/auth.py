import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import EmailStr, Field, ValidationInfo, field_validator

from app.core.validation import (
    clean_text,
    normalize_person_name,
    normalize_phone,
    validate_date_of_birth,
    validate_email,
)
from app.schemas.common import CamelModel, StrictCamelModel


class RoleGrant(CamelModel):
    edition_id: uuid.UUID | None
    edition_name: str | None = None
    role: str


class MeResponse(CamelModel):
    id: uuid.UUID
    full_name: str
    email: str
    picture_url: str | None = None
    status: str
    phone: str | None = None
    roles: list[RoleGrant] = []
    auth_level: str
    mfa_enabled: bool = False
    mfa_required: bool = False
    profile_complete: bool = False
    current_edition_id: uuid.UUID | None = None
    created_at: datetime | None = None


class MeEnvelope(CamelModel):
    data: MeResponse


class DevLoginRequest(StrictCamelModel):
    role: str = "participant"
    email: str | None = None


class CsrfResponse(CamelModel):
    csrf_token: str


class SessionInfo(CamelModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    idle_expires_at: datetime
    auth_level: str
    ip_prefix: str | None = None
    user_agent_hash: str | None = None
    current: bool = False


class ProfilePatch(StrictCamelModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=24)
    college_name: str | None = Field(default=None, max_length=200)
    university_name: str | None = Field(default=None, max_length=200)
    course: str | None = Field(default=None, max_length=120)
    branch: str | None = Field(default=None, max_length=120)
    year_of_study: int | None = Field(default=None, ge=1, le=6)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    gender: Literal["male", "female"] | None = None
    food_preference: Literal["veg", "non_veg"] | None = None
    needs_accommodation: bool | None = None
    date_of_birth: date | None = None
    student_identifier: str | None = Field(default=None, max_length=60)
    institution_email: str | None = Field(default=None, max_length=320)

    @field_validator("full_name")
    @classmethod
    def _full_name(cls, value: str | None) -> str | None:
        return None if value is None else normalize_person_name(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        return normalize_phone(value)

    @field_validator("institution_email")
    @classmethod
    def _institution_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return validate_email(value, field="Institution email")

    @field_validator("date_of_birth")
    @classmethod
    def _date_of_birth(cls, value: date | None) -> date | None:
        return validate_date_of_birth(value)

    @field_validator("college_name", "university_name", "course", "branch", "city", "state")
    @classmethod
    def _free_text(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        label = {
            "college_name": "College name",
            "university_name": "University name",
            "course": "Course",
            "branch": "Branch",
            "city": "City",
            "state": "State",
        }.get(info.field_name, "This field")
        return clean_text(value, field=label)


class ProfileResponse(CamelModel):
    full_name: str
    email: str
    phone: str | None = None
    college_name: str | None = None
    university_name: str | None = None
    course: str | None = None
    branch: str | None = None
    year_of_study: int | None = None
    city: str | None = None
    state: str | None = None
    gender: Literal["male", "female"] | None = None
    food_preference: Literal["veg", "non_veg"] | None = None
    needs_accommodation: bool = False
    date_of_birth: date | None = None
    student_identifier_last4: str | None = None
    institution_email: str | None = None
    profile_complete: bool
    profile_locked: bool = False


class MfaSetupResponse(CamelModel):
    otpauth_uri: str
    secret: str
    secret_preview: str


class MfaVerifyRequest(StrictCamelModel):
    code: str = Field(min_length=6, max_length=8)


class MfaChallengeRequest(StrictCamelModel):
    code: str | None = Field(default=None, max_length=8)
    recovery_code: str | None = Field(default=None, max_length=24)


class RecoveryCodesResponse(CamelModel):
    recovery_codes: list[str]


class DeletionRequestResponse(CamelModel):
    requested: bool
    message: str


class AdminInviteCreate(StrictCamelModel):
    email: EmailStr
    roles: list[str] = Field(min_length=1)
    edition_id: uuid.UUID | None = None


class AdminInviteResponse(CamelModel):
    invite_url: str
    expires_at: datetime
    email: str


class MembershipGrant(CamelModel):
    email: EmailStr
    role: str
    edition_id: uuid.UUID | None = None
    status: str = "active"


__all__ = [
    "RoleGrant",
    "MeResponse",
    "MeEnvelope",
    "DevLoginRequest",
    "CsrfResponse",
    "SessionInfo",
    "ProfilePatch",
    "ProfileResponse",
    "MfaSetupResponse",
    "MfaVerifyRequest",
    "MfaChallengeRequest",
    "RecoveryCodesResponse",
    "DeletionRequestResponse",
    "AdminInviteCreate",
    "AdminInviteResponse",
    "MembershipGrant",
]

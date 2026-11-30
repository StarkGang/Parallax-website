"""Request contracts for college registration, verification and configuration."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field, ValidationInfo, field_validator, model_validator

from app.core.validation import (
    clean_text,
    normalize_person_name,
    normalize_phone,
    validate_date_of_birth,
    validate_email,
)
from app.schemas.common import StrictCamelModel

DOC_CODES = {"photo", "college_id", "iste_card"}

# Field names as they are introduced to the person filling the form.
_FREE_TEXT_LABELS = {
    "college_name": "College name",
    "university_name": "University name",
    "course": "Course",
    "branch": "Branch",
    "year_of_study": "Year of study",
    "city": "City",
    "state": "State",
}


def _clean_free_text(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    return clean_text(value, field=_FREE_TEXT_LABELS.get(field_name, "This field"))


class DocumentRequirement(StrictCamelModel):
    type: str = Field(min_length=2, max_length=40)
    label: str = Field(min_length=2, max_length=160)
    required: bool = True


class RegistrationProfile(StrictCamelModel):
    category_id: uuid.UUID
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(max_length=320)
    phone: str | None = Field(default=None, max_length=24)
    college_name: str = Field(default="", max_length=200)
    course: str | None = Field(default=None, max_length=120)
    branch: str | None = Field(default=None, max_length=120)
    year_of_study: str | None = Field(default=None, max_length=40)
    date_of_birth: date | None = None
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    # Asked while buying a pass; the desk, kitchen and hostel read them.
    gender: Literal["male", "female"] | None = None
    food_preference: Literal["veg", "non_veg"] | None = None
    needs_accommodation: bool = False

    @field_validator("full_name")
    @classmethod
    def _full_name(cls, value: str) -> str:
        return normalize_person_name(value)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        return validate_email(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        return normalize_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def _date_of_birth(cls, value: date | None) -> date | None:
        return validate_date_of_birth(value)

    @field_validator("college_name", "course", "branch", "year_of_study", "city", "state")
    @classmethod
    def _free_text(cls, value: str | None, info: ValidationInfo) -> str | None:
        return _clean_free_text(value, info.field_name)


class CategoryChangeRequest(StrictCamelModel):
    category_id: uuid.UUID
    note: str | None = Field(default=None, max_length=1000)


class RegistrationDecision(StrictCamelModel):
    decision: Literal["approved", "rejected"]
    reason_code: str | None = Field(default=None, max_length=60)
    reason: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)
    initiate_refund: bool = True
    refund_events: bool = True
    # Override the edition's stay-refund policy for this rejection: True
    # refunds the hostel charge too, False keeps it back, None follows policy.
    refund_stay: bool | None = None
    # Full or partial pass refund. Omitted/None refunds everything still
    # refundable; a smaller amount records a partial refund instead.
    refund_amount_paise: int | None = Field(default=None, gt=0)


class RequestDocuments(StrictCamelModel):
    documents: list[str] = Field(default_factory=list)
    message: str = Field(min_length=3, max_length=2000)
    refund_pass_on_expiry: bool = True
    refund_events_on_expiry: bool = True


class RegistrationNote(StrictCamelModel):
    note: str = Field(min_length=1, max_length=2000)


class RefundAction(StrictCamelModel):
    action: Literal["initiate", "processing", "completed", "failed", "retry"]
    amount_paise: int | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=2000)
    gateway_refund_id: str | None = Field(default=None, max_length=120)
    # Override the edition's stay-refund policy for this action: True returns
    # the hostel charge too, False keeps it back, None follows the policy.
    refund_stay: bool | None = None
    # Why the money is going back. Required to initiate; the ledger is the
    # audit trail, so a refund must carry a reason.
    reason_code: str | None = Field(default=None, max_length=40)
    # Client-generated key so a double-click cannot queue the same refund twice.
    idempotency_key: str | None = Field(default=None, max_length=128)
    # Cancel the registration (pass/QR/seats/bed revoked) and refund only the
    # entered amount; the unrefunded remainder is retained.
    cancel_registration: bool = False
    # Item-based refund: ``event:{registrationId}`` or ``stay``. Null = amount refund.
    item_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _require_reason_for_initiate(self) -> "RefundAction":
        if self.action == "initiate" and not (
            self.reason_code and self.note and self.note.strip()
        ):
            raise ValueError(
                "A reason code and note are required to initiate a refund."
            )
        return self


class PaymentVerification(StrictCamelModel):
    order_id: uuid.UUID
    razorpay_payment_id: str = Field(min_length=3, max_length=120)
    razorpay_signature: str = Field(min_length=10, max_length=256)


class CategoryChangeDecision(StrictCamelModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=2000)
    settlement: Literal["additional_payment", "refund", "none"] | None = None


class NotificationTemplates(StrictCamelModel):
    payment_success: str | None = None
    submitted: str | None = None
    approved: str | None = None
    rejected: str | None = None
    documents_correction: str | None = None
    refund_initiated: str | None = None
    refund_completed: str | None = None
    refund_failed: str | None = None


class DocumentLinkUpload(StrictCamelModel):
    url: str = Field(min_length=10, max_length=500)


class RegistrationSettingsUpdate(StrictCamelModel):
    registration_enabled: bool | None = None
    opens_at: datetime | None = None
    closes_at: datetime | None = None
    accepted_formats: list[str] | None = None
    max_upload_bytes: int | None = Field(default=None, ge=1024, le=20_971_520)
    allow_resubmission: bool | None = None
    allow_participant_cancellation: bool | None = None
    allow_drive_links: bool | None = None
    broadcast_url: str | None = Field(default=None, max_length=500)
    helpdesk_phone: str | None = Field(default=None, max_length=40)
    payment_instructions: str | None = Field(default=None, max_length=4000)
    refund_policy: str | None = Field(default=None, max_length=4000)
    approval_message: str | None = Field(default=None, max_length=2000)
    rejection_message: str | None = Field(default=None, max_length=2000)
    notification_templates: dict | None = None
    # Hostel stay / accommodation controls.
    stay_enabled: bool | None = None
    stay_limit: int | None = Field(default=None, ge=0, le=100_000)
    stay_fee_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    stay_refundable: bool | None = None
    platform_fee_on_stay: bool | None = None
    stay_hold_minutes: int | None = Field(default=None, ge=0, le=1440)

    @field_validator("broadcast_url", mode="before")
    @classmethod
    def _validate_broadcast_url(cls, value: str | None) -> str | None:
        # Rendered as a link target in the participant portal; only http(s) or
        # site-relative paths may be stored.
        from app.core.text import safe_link_url

        return safe_link_url(value)

    @field_validator("accepted_formats")
    @classmethod
    def known_formats(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        allowed = {"pdf", "jpg", "jpeg", "png"}
        cleaned = sorted({item.strip().lower().lstrip(".") for item in value if item.strip()})
        if not cleaned:
            raise ValueError("Accept at least one file format")
        unknown = set(cleaned) - allowed
        if unknown:
            raise ValueError(f"Unsupported file format(s): {', '.join(sorted(unknown))}")
        return cleaned


class RegistrationCategoryUpdate(StrictCamelModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    fee_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    enabled: bool | None = None
    display_order: int | None = Field(default=None, ge=0, le=999)
    required_documents: list[DocumentRequirement] | None = None

    @field_validator("required_documents")
    @classmethod
    def known_documents(cls, value: list[DocumentRequirement] | None):
        if value is None:
            return None
        seen: set[str] = set()
        for item in value:
            if item.type not in DOC_CODES:
                raise ValueError(f"Unknown document type '{item.type}'")
            if item.type in seen:
                raise ValueError("Each document type may appear only once")
            seen.add(item.type)
        return value


class RegistrationConfigUpdate(StrictCamelModel):
    settings: RegistrationSettingsUpdate | None = None
    categories: dict[str, RegistrationCategoryUpdate] = Field(default_factory=dict)


class AdminRegistrationDetailsUpdate(StrictCamelModel):
    """A desk correction. Same rules as the attendee's own form: the desk fixes
    typos, it does not get to store a name no ID card could carry."""

    full_name: str = Field(min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=24)
    college_name: str = Field(min_length=2, max_length=200)
    course: str | None = Field(default=None, max_length=120)
    branch: str | None = Field(default=None, max_length=120)
    year_of_study: str | None = Field(default=None, max_length=40)
    date_of_birth: date | None = None
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    gender: Literal["male", "female"] | None = None
    food_preference: Literal["veg", "non_veg"] | None = None
    needs_accommodation: bool = False

    @field_validator("full_name")
    @classmethod
    def _full_name(cls, value: str) -> str:
        return normalize_person_name(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        return normalize_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def _date_of_birth(cls, value: date | None) -> date | None:
        return validate_date_of_birth(value)

    @field_validator("college_name", "course", "branch", "year_of_study", "city", "state")
    @classmethod
    def _free_text(cls, value: str | None, info: ValidationInfo) -> str | None:
        return _clean_free_text(value, info.field_name)


class CancellationApproval(StrictCamelModel):
    """Approve a participant's cancellation request. The note is optional."""

    note: str | None = Field(default=None, max_length=2000)


class CancellationRejection(StrictCamelModel):
    """Reject a request. The participant is told why, so a note is required."""

    note: str = Field(min_length=5, max_length=2000)


__all__ = [
    "DocumentRequirement",
    "RegistrationProfile",
    "AdminRegistrationDetailsUpdate",
    "CategoryChangeRequest",
    "CancellationApproval",
    "CancellationRejection",
    "RegistrationDecision",
    "RequestDocuments",
    "RegistrationNote",
    "RefundAction",
    "PaymentVerification",
    "CategoryChangeDecision",
    "NotificationTemplates",
    "RegistrationSettingsUpdate",
    "RegistrationCategoryUpdate",
    "RegistrationConfigUpdate",
]

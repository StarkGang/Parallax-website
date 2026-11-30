"""Input rules for attendee identity fields.

These run without a database: the point is the contract the API enforces on a
phone number, an email, a name and a date of birth.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.core.validation import (
    normalize_person_name,
    normalize_phone,
    validate_date_of_birth,
    validate_email,
)
from app.schemas.registration import AdminRegistrationDetailsUpdate, RegistrationProfile


def profile(**overrides):
    body = {
        "categoryId": str(uuid.uuid4()),
        "fullName": "Meera Suresh",
        "email": "meera@example.test",
        "phone": "9876543210",
        "collegeName": "NSS College of Engineering",
        "course": "B.Tech",
        "branch": "Computer Science",
        "yearOfStudy": "3",
        "dateOfBirth": "2005-04-12",
        "city": "Palakkad",
        "state": "Kerala",
        "gender": "female",
        "foodPreference": "veg",
        "needsAccommodation": False,
    }
    body.update(overrides)
    return body


@pytest.mark.parametrize(
    "typed",
    [
        "9876543210",
        "98765 43210",
        "98765-43210",
        "+91 98765 43210",
        "+919876543210",
        "09876543210",
        "0091 98765 43210",
        "(+91) 98765 43210",
        "91 9876543210",
        "+91 (0) 98765 43210",
    ],
)
def test_phone_accepts_human_formats(typed: str) -> None:
    assert normalize_phone(typed) == "+919876543210"


def test_phone_is_lenient_about_the_national_number() -> None:
    assert normalize_phone("0484 234 5678") == "+914842345678"  # landline
    assert normalize_phone("1234567890") == "+911234567890"
    assert normalize_phone("9999999999") == "+919999999999"


def test_phone_keeps_international_numbers() -> None:
    assert normalize_phone("+44 20 7946 0958") == "+442079460958"
    assert normalize_phone("+1 (415) 555-2671") == "+14155552671"
    assert normalize_phone(None) is None
    assert normalize_phone("   ") is None


@pytest.mark.parametrize(
    "typed",
    ["call me", "98765abcde", "987654321", "+91 12345", "4420794609589", "98765 4321🙂"],
)
def test_phone_rejects_unreachable_numbers(typed: str) -> None:
    with pytest.raises(ValueError):
        normalize_phone(typed)


def test_email_is_lowercased_and_validated() -> None:
    assert validate_email(" Meera@Example.Test ") == "meera@example.test"
    for typed in [
        "",
        "meera",
        "meera@",
        "@example.test",
        "me era@example.test",
        "meera@example",
        "meera@example.test🙂",
    ]:
        with pytest.raises(ValueError):
            validate_email(typed)


def test_names_refuse_emoji_and_numbers() -> None:
    assert normalize_person_name("  Meera   Suresh ") == "Meera Suresh"
    assert normalize_person_name("D'Souza") == "D'Souza"
    assert normalize_person_name("മീര സുരേഷ്") == "മീര സുരേഷ്"
    for bad in ["Meera 🎉", "R2D2", "12345", "<script>", "A"]:
        with pytest.raises(ValueError):
            normalize_person_name(bad)


def test_date_of_birth_must_be_past_and_plausible() -> None:
    today = date(2026, 6, 15)
    assert validate_date_of_birth(date(2005, 4, 12), today=today) == date(2005, 4, 12)
    for bad in [today + timedelta(days=1), date(2024, 1, 1), date(1899, 1, 1)]:
        with pytest.raises(ValueError):
            validate_date_of_birth(bad, today=today)


def test_profile_schema_cleans_what_it_stores() -> None:
    clean = RegistrationProfile(**profile(phone="+91 98765 43210", email=" MEERA@Example.Test "))
    assert clean.phone == "+919876543210"
    assert clean.email == "meera@example.test"


@pytest.mark.parametrize(
    "overrides",
    [
        {"dateOfBirth": (date.today() + timedelta(days=365)).isoformat()},
        {"fullName": "Meera 🎉"},
        {"fullName": "R2D2"},
        {"email": "not-an-email"},
        {"phone": "12345"},
        {"phone": "+91 12345"},
        {"collegeName": "NSS 🎓 College"},
    ],
)
def test_profile_schema_rejects_bad_input(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        RegistrationProfile(**profile(**overrides))


def test_desk_correction_follows_the_same_rules() -> None:
    """The organiser desk edits a registration, it does not bypass validation."""
    clean = AdminRegistrationDetailsUpdate(
        fullName="  Meera   Suresh ",
        phone="98765 43210",
        collegeName="NSS College of Engineering",
    )
    assert clean.full_name == "Meera Suresh"
    assert clean.phone == "+919876543210"

    for bad in (
        {"fullName": "R2D2"},
        {"fullName": "Meera 🎉"},
        {"dateOfBirth": (date.today() + timedelta(days=1)).isoformat()},
        {"phone": "12345"},
        {"collegeName": "NSS 🎓 College"},
    ):
        body = {"fullName": "Meera Suresh", "collegeName": "NSS College", **bad}
        with pytest.raises(ValidationError):
            AdminRegistrationDetailsUpdate(**body)

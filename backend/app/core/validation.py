"""Canonical validation for attendee-supplied identity fields.

Every place that accepts a phone number, email, name or date of birth funnels
through here, so the registration form, the profile screen and the organiser
desk agree on what is acceptable. Messages are plain, professional sentences:
they are returned to the caller as the ``message`` of a field error.

The browser applies friendlier worded rules of its own (see
``frontend/src/lib/validate.js``); this layer is the guarantee.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# Characters that decorate a string but never belong in a name, an address or
# an official record. Unicode puts emoji, pictographs and flags in the symbol
# categories, so the rule is spelled out by category instead of by code range.
_DECORATIVE_CATEGORIES = frozenset({"So", "Sk", "Me"})
_JOINING_CHARS = frozenset({"\u200d"})  # zero width joiner


def _is_decorative(char: str) -> bool:
    code = ord(char)
    if unicodedata.category(char) in _DECORATIVE_CATEGORIES:
        return True
    if char in _JOINING_CHARS:
        return True
    # Variation selectors (emoji presentation) and keycap marks.
    if 0xFE00 <= code <= 0xFE0F or code == 0x20E3:
        return True
    # Regional indicators spell flags.
    if 0x1F1E6 <= code <= 0x1F1FF:
        return True
    return False


def has_emoji(value: str | None) -> bool:
    return any(_is_decorative(char) for char in str(value or ""))


def strip_emoji(value: str | None) -> str:
    return "".join(char for char in str(value or "") if not _is_decorative(char))


_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_DIGITS_ONLY_RE = re.compile(r"^\d+$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}$")
_PHONE_STRIP_RE = re.compile(r"[\s\-.()\u2010-\u2015]")

MIN_ATTENDEE_AGE = 15
MAX_ATTENDEE_AGE = 100


def clean_text(
    value: str | None,
    *,
    field: str,
    required: bool = False,
    max_length: int | None = None,
) -> str:
    """Trim, collapse whitespace and refuse emoji and control characters."""
    if has_emoji(value):
        raise ValueError(f"{field} cannot contain emoji or decorative symbols.")
    text = strip_emoji(value)
    text = _CONTROL_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if required and not text:
        raise ValueError(f"{field} is required.")
    if max_length is not None and len(text) > max_length:
        raise ValueError(f"{field} must be at most {max_length} characters.")
    return text


def normalize_person_name(value: str | None, *, field: str = "Full name") -> str:
    """A name that can be printed on a pass and matched against an ID card."""
    text = clean_text(value, field=field, required=True, max_length=160)
    if _DIGITS_ONLY_RE.match(text):
        raise ValueError(f"{field} cannot be only numbers.")
    if sum(1 for char in text if char.isalpha()) < 2:
        raise ValueError(f"{field} must contain at least two letters.")
    for char in text:
        # Letters in any script, plus the combining marks Malayalam, Tamil and
        # Devanagari need to spell a name; then the punctuation names carry.
        category = unicodedata.category(char)
        if category.startswith(("L", "M")) or char in " .'-":
            continue
        raise ValueError(
            f"{field} can only contain letters, spaces, dots, apostrophes and hyphens."
        )
    return text


def normalize_phone(value: str | None, *, field: str = "Mobile number") -> str | None:
    """Accept anything that dials, store E.164.

    Lenient on purpose: ``9876543210``, ``09876543210``, ``0484 234 5678``,
    ``91 9876543210``, ``+91 98765 43210``, ``+91 (0) 98765 43210``,
    ``+44 20 7946 0958`` and ``+1 415 555 2671`` all normalise. Letters, emoji
    and numbers too short to dial do not.
    """
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if has_emoji(raw):
        raise ValueError(f"{field} must contain digits only.")
    if re.search(r"[A-Za-z]", raw):
        raise ValueError(f"{field} must contain digits only.")

    compact = _PHONE_STRIP_RE.sub("", raw)
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if not re.fullmatch(r"\+?\d+", compact):
        raise ValueError(
            f"{field} may only contain digits, spaces, hyphens, dots, parentheses and one leading +."
        )

    had_plus = compact.startswith("+")
    digits = compact[1:] if had_plus else compact

    if not had_plus:
        # Indian shapes: the plain number, with its trunk 0, or with 91 in front.
        if len(digits) == 10:
            return f"+91{digits}"
        if len(digits) == 11 and digits.startswith("0"):
            return f"+91{digits[1:]}"
        if len(digits) == 12 and digits.startswith("91"):
            return f"+91{digits[2:]}"
    elif digits.startswith("91"):
        # +91, with or without the redundant trunk 0 before the number.
        national = digits[2:]
        if national.startswith("0"):
            national = national[1:]
        if len(national) == 10:
            return f"+91{national}"
        raise ValueError(
            f"{field} as an Indian number is +91 followed by 10 digits, for example +91 98765 43210."
        )

    if had_plus and 8 <= len(digits) <= 15:
        return f"+{digits}"
    raise ValueError(
        f"{field} is too short; use the 10 digit number or add a country code such as +91."
    )


def validate_email(value: str | None, *, field: str = "Email address") -> str:
    if has_emoji(value):
        raise ValueError(f"{field} cannot contain emoji.")
    text = strip_emoji(value).strip().lower()
    if not text:
        raise ValueError(f"{field} is required.")
    if re.search(r"\s", text):
        raise ValueError(f"{field} cannot contain spaces.")
    if not _EMAIL_RE.match(text):
        raise ValueError(f"{field} is not a valid address, for example name@college.edu.")
    if len(text) > 320:
        raise ValueError(f"{field} must be at most 320 characters.")
    return text


def validate_date_of_birth(
    value: date | None,
    *,
    field: str = "Date of birth",
    today: date | None = None,
    min_age: int = MIN_ATTENDEE_AGE,
    max_age: int = MAX_ATTENDEE_AGE,
) -> date | None:
    if value is None:
        return None
    today = today or date.today()
    if value > today:
        raise ValueError(f"{field} cannot be in the future.")
    age = today.year - value.year - ((today.month, today.day) < (value.month, value.day))
    if age > max_age:
        raise ValueError(f"{field} is more than {max_age} years in the past; check the year.")
    if age < min_age:
        raise ValueError(f"Attendees must be at least {min_age} years old.")
    return value


__all__ = [
    "MAX_ATTENDEE_AGE",
    "MIN_ATTENDEE_AGE",
    "clean_text",
    "has_emoji",
    "normalize_person_name",
    "normalize_phone",
    "strip_emoji",
    "validate_date_of_birth",
    "validate_email",
]

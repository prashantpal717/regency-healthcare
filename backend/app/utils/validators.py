"""Shared Pydantic field-validation helpers for patient-facing schemas.

Centralises the Indian-mobile and human-name rules so registration,
profile edits, and the caregiver "add dependent" wizard enforce identical
input validation instead of drifting — each previously had its own
loose, slightly different check (QA audit 2026-07).
"""

from __future__ import annotations

import re
from datetime import date

# Indian mobile numbers: exactly 10 digits, first digit 6-9 (TRAI numbering
# plan — landline/short-code ranges start 0-5).
_INDIAN_MOBILE_RE = re.compile(r"^[6-9]\d{9}$")

# Human names: letters (incl. common diacritics), spaces, and the
# punctuation that legitimately appears in Indian names (hyphen, period,
# apostrophe). Rejects digits and other special characters.
_HUMAN_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,119}$")

MAX_REASONABLE_AGE = 120

# Global-standard password floor: 8+ characters with at least one letter
# and one digit. Applied only where a NEW password is being SET (register,
# change-password's new_password, reset-password's new_password) — never
# on login/old-password fields, which must keep accepting already-issued
# passwords (including the 4-character seeded demo password "1234").
MIN_PASSWORD_LENGTH = 8
_PASSWORD_HAS_LETTER_RE = re.compile(r"[A-Za-z]")
_PASSWORD_HAS_DIGIT_RE = re.compile(r"\d")


def normalize_indian_mobile(v: str) -> str:
    """Strip non-digits, keep the last 10, and enforce the 6-9 leading digit rule.

    Raises ``ValueError`` (caught by Pydantic and surfaced as a 422) when the
    result isn't a plausible Indian mobile number.
    """
    digits = "".join(ch for ch in v if ch.isdigit())
    if len(digits) < 10:
        raise ValueError("Mobile must contain at least 10 digits")
    last10 = digits[-10:]
    if not _INDIAN_MOBILE_RE.match(last10):
        raise ValueError(
            "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9"
        )
    return last10


def validate_human_name(v: str) -> str:
    """Collapse whitespace and reject digits/special characters in a name."""
    collapsed = " ".join(v.strip().split())
    if not _HUMAN_NAME_RE.match(collapsed):
        raise ValueError(
            "Name must contain only letters, spaces, and . ' - characters"
        )
    return collapsed


def reject_future_or_unrealistic_dob(v: date) -> date:
    """Data-integrity floor for any date of birth: not in the future, not > 120y old."""
    today = date.today()
    if v > today:
        raise ValueError("Date of birth cannot be in the future")
    age = today.year - v.year - ((today.month, today.day) < (v.month, v.day))
    if age > MAX_REASONABLE_AGE:
        raise ValueError("Please enter a valid date of birth")
    return v


def calc_age(dob: date) -> int:
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def normalize_mobile_for_matching(v: str) -> str:
    """Best-effort normalize a phone to the canonical bare-10-digit format
    used by ``User.mobile``, for identity-matching lookups.

    External booking channels (Aria voice/chat, WhatsApp, guest web booking)
    each receive phone numbers in different raw shapes — with or without a
    country code, with spaces/dashes, or (WhatsApp) the 12-digit ``wa_id``.
    Matching those raw strings directly against ``User.mobile`` (always the
    bare 10-digit form set at portal registration) silently fails and
    creates a duplicate/orphan Patient instead of linking the existing
    account — the appointment then never shows up anywhere the real patient
    looks.

    Unlike ``normalize_indian_mobile`` (used at request-schema boundaries,
    where an invalid mobile should reject the request), this NEVER raises —
    a lookup/create flow must still work for input that doesn't reduce to a
    valid Indian mobile (falls back to a plain stripped string), it just
    won't match an existing account in that edge case.
    """
    try:
        return normalize_indian_mobile(v)
    except ValueError:
        return v.strip()


def validate_password_strength(v: str) -> str:
    """Global-standard floor for a newly-set password: 8+ chars, at least
    one letter and one digit. Raises ``ValueError`` (Pydantic → 422)."""
    if len(v) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if not _PASSWORD_HAS_LETTER_RE.search(v):
        raise ValueError("Password must contain at least one letter")
    if not _PASSWORD_HAS_DIGIT_RE.search(v):
        raise ValueError("Password must contain at least one digit")
    return v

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

"""Unit tests for the account-creation password policy and the
cross-channel mobile-normalization helper used to link external bookings
(Aria chatbot, WhatsApp, voice, guest web) to the correct portal patient.

Pure unit tests — no DB, no HTTP client, no Redis. `conftest.py` still runs
(sets required env vars before `app.*` imports), but nothing here touches
a real database or network.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.auth import (
    ChangePasswordRequest,
    PatientLoginRequest,
    PatientRegisterRequest,
    ResetPasswordRequest,
)
from app.utils.validators import (
    MIN_PASSWORD_LENGTH,
    normalize_mobile_for_matching,
    validate_password_strength,
)

# ── validate_password_strength ───────────────────────────────────────────────


def test_password_strength_accepts_valid_password() -> None:
    assert validate_password_strength("abcd1234") == "abcd1234"


@pytest.mark.parametrize(
    "bad_password",
    [
        "short1",       # too short (6 chars, has letter+digit)
        "abcdefgh",     # 8 chars but no digit
        "12345678",     # 8 digits but no letter
        "",
    ],
)
def test_password_strength_rejects_weak_passwords(bad_password: str) -> None:
    with pytest.raises(ValueError):
        validate_password_strength(bad_password)


def test_min_password_length_is_at_least_eight() -> None:
    # Guards against silently regressing the policy back toward the old
    # 4-character floor.
    assert MIN_PASSWORD_LENGTH >= 8


# ── Pydantic schema wiring: new-password fields enforce the policy ──────────


def _valid_register_kwargs(**overrides: object) -> dict:
    base = dict(
        mobile="9876543210",
        password="abcd1234",
        full_name="Test Patient",
        date_of_birth="1990-01-01",
        consent_data_processing=True,
    )
    base.update(overrides)
    return base


def test_register_request_accepts_strong_password() -> None:
    req = PatientRegisterRequest(**_valid_register_kwargs())
    assert req.password == "abcd1234"


@pytest.mark.parametrize("weak_password", ["1234", "abcdefgh", "12345678"])
def test_register_request_rejects_weak_password(weak_password: str) -> None:
    with pytest.raises(ValidationError):
        PatientRegisterRequest(**_valid_register_kwargs(password=weak_password))


def test_change_password_new_password_enforces_policy() -> None:
    with pytest.raises(ValidationError):
        ChangePasswordRequest(old_password="1234", new_password="1234")
    # A valid new password with a legacy-style (short) old password is fine —
    # old_password just has to match what's already stored, whatever that is.
    req = ChangePasswordRequest(old_password="1234", new_password="abcd1234")
    assert req.new_password == "abcd1234"


def test_reset_password_new_password_enforces_policy() -> None:
    with pytest.raises(ValidationError):
        ResetPasswordRequest(reset_token="tok", new_password="weak")
    req = ResetPasswordRequest(reset_token="tok", new_password="abcd1234")
    assert req.new_password == "abcd1234"


def test_login_request_still_accepts_legacy_four_char_password() -> None:
    """Critical regression guard: login must NOT adopt the new 8-char floor,
    or every seeded demo patient (password "1234") would be locked out."""
    req = PatientLoginRequest(mobile="9876543210", password="1234")
    assert req.password == "1234"


# ── normalize_mobile_for_matching ────────────────────────────────────────────


def test_normalize_bare_ten_digit_mobile_is_unchanged() -> None:
    assert normalize_mobile_for_matching("9876543210") == "9876543210"


def test_normalize_strips_91_country_code() -> None:
    # The WhatsApp wa_id shape (12 digits, "91" + bare mobile).
    assert normalize_mobile_for_matching("919876543210") == "9876543210"


def test_normalize_strips_plus_91_and_spacing() -> None:
    assert normalize_mobile_for_matching("+91 98765 43210") == "9876543210"


def test_normalize_never_raises_on_unparseable_input() -> None:
    # Guest-booking / voice channels must never hard-fail a lookup — just
    # fall back to a stripped string that won't match anything, rather than
    # raising and breaking the booking flow.
    assert normalize_mobile_for_matching("  not-a-phone  ") == "not-a-phone"


def test_normalize_makes_whatsapp_and_portal_formats_match() -> None:
    """The actual bug being fixed: a WhatsApp wa_id and a portal-registered
    mobile for the same person must normalize to the same string so the
    identity lookup finds the existing Patient instead of creating an
    orphan one."""
    portal_registered = normalize_mobile_for_matching("9876543210")
    whatsapp_wa_id = normalize_mobile_for_matching("919876543210")
    assert portal_registered == whatsapp_wa_id

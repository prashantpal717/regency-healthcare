"""Unit tests for the demo-profile guard.

Covers the raw predicate + representative call sites (auth self-registration,
front-desk walk-in, OTP first-time sign-in) to make sure a protected demo
number can't be bound to a fresh account through any user-facing path.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.services import auth_service, booking_identity, front_desk_service
from app.services.demo_profile_guard import (
    PROTECTED_DEMO_MOBILES,
    assert_mobile_not_protected,
)


# ── raw predicate ────────────────────────────────────────────────────────────


def test_predicate_raises_for_each_protected_mobile() -> None:
    for m in PROTECTED_DEMO_MOBILES:
        with pytest.raises(ValueError, match="reserved for the MVP demo"):
            assert_mobile_not_protected(m)


def test_predicate_allows_unprotected_mobiles() -> None:
    for m in ("9000000000", "8888888888", "6387675925"):
        assert_mobile_not_protected(m)  # no raise


def test_predicate_allows_none_or_empty() -> None:
    assert_mobile_not_protected(None)
    assert_mobile_not_protected("")


def test_predicate_disabled_via_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROTECT_DEMO_PROFILES", "0")
    for m in PROTECTED_DEMO_MOBILES:
        assert_mobile_not_protected(m)  # override → no raise


# ── auth_service.register_patient ────────────────────────────────────────────


class _RegisterPayload:
    """Minimal duck-typed ``PatientRegisterRequest``."""

    def __init__(self, mobile: str) -> None:
        self.mobile = mobile
        self.password = "Str0ngPass!"
        self.email = None
        self.full_name = "Impostor"
        self.date_of_birth = None
        self.gender = None
        self.blood_group = None
        self.conditions = None
        self.allergies = None
        self.emergency_contact = None
        self.consent_data_processing = True
        self.consent_marketing = False
        self.consent_abdm_sharing = False
        self.address_line1 = None
        self.address_line2 = None
        self.landmark = None
        self.city = None
        self.state = None
        self.country = None
        self.pincode = None
        self.district = None


async def test_register_patient_refuses_protected_mobile(db: AsyncSession) -> None:
    payload = _RegisterPayload(mobile=next(iter(PROTECTED_DEMO_MOBILES)))
    with pytest.raises(ValueError, match="reserved for the MVP demo"):
        await auth_service.register_patient(payload, db)
    # DB must not have gained a user row.
    existing = (
        await db.execute(select(User).where(User.mobile == payload.mobile))
    ).scalar_one_or_none()
    assert existing is None


# ── front_desk_service.register_patient ──────────────────────────────────────


async def test_front_desk_register_refuses_protected_mobile(db: AsyncSession) -> None:
    protected = next(iter(PROTECTED_DEMO_MOBILES))
    with pytest.raises(ValueError, match="reserved for the MVP demo"):
        await front_desk_service.register_patient(
            phone=protected, name="Impostor", dob=None, gender=None, db=db,
        )


# ── booking_identity.resolve_or_create_patient ───────────────────────────────


async def test_booking_identity_refuses_protected_mobile(db: AsyncSession) -> None:
    protected = next(iter(PROTECTED_DEMO_MOBILES))
    # Wipe any existing user on this number so we hit the create branch.
    existing = (
        await db.execute(select(User).where(User.mobile == protected))
    ).scalar_one_or_none()
    if existing is not None:
        pytest.skip("protected number already has a real user in the DB")
    with pytest.raises(ValueError, match="reserved for the MVP demo"):
        await booking_identity.resolve_online_patient(
            db=db, phone=protected, patient_id=None,
            new_patient_name="Impostor", new_patient_dob=None,
        )

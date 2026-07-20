"""Booking identity — OTP-verified phone → patient roster / new profile (M19.9-FIX6).

The public booking flow no longer free-types a name. Instead:

1. ``verify_and_roster(phone, otp)`` — verifies + consumes the OTP, marks the
   phone "verified" in Redis for ``settings.BOOKING_VERIFY_TTL`` seconds, and
   returns every patient already registered under that number (self +
   dependents — the caregiver model allows one phone → many patients).
2. The client then books for an **existing** patient (``patient_id``) or a
   **new** one (``name`` + ``dob``). ``resolve_online_patient`` enforces that
   the phone is still verified and that any chosen ``patient_id`` actually
   belongs to that number, then returns the Patient (creating + auto-
   registering a claimable profile for a new family member).

This is what makes the "(name + phone) identity" structural rather than
string-matched: each family member is a distinct Patient row under one
OTP-verified phone, so a parent booking for a child never collides with the
parent's own appointments.
"""

from __future__ import annotations

from datetime import date as date_cls
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.caregiver import (
    CaregiverProfile,
    CaregiverRelationship,
    RelationshipStatus,
)
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.services import auth_service
from app.services.demo_profile_guard import assert_mobile_not_protected
from app.utils.validators import normalize_mobile_for_matching

log = structlog.get_logger()


def _verify_key(phone: str) -> str:
    return f"booking_verified:{phone.strip()}"


def _compute_age(dob: date_cls | None) -> int | None:
    if dob is None:
        return None
    today = date_cls.today()
    return max(0, today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)))


async def roster(phone: str, db: AsyncSession) -> list[dict]:
    """Patients registered under a phone (oldest first), for the dropdown.

    Includes both patients directly owned by the phone's ``User``
    (``Patient.user_id``) and any dependents linked to that user through an
    *active* ``CaregiverRelationship`` — dependents added via the caregiver
    wizard have ``Patient.user_id IS NULL`` (they have no login of their
    own) and only resolve through the relationship table, so both sources
    must be queried for the roster to be complete.

    Public (not ``_``-prefixed): also called by
    ``app.services.whatsapp_identity_service`` (Aria-on-WhatsApp Phase 2) to
    resolve a ``wa_id`` to the same patient roster the booking flow uses.
    """
    # Normalize before matching — callers pass phones in inconsistent raw
    # formats (country-code-prefixed, WhatsApp's 12-digit wa_id, etc.) that
    # otherwise fail to match the bare-10-digit format stored on
    # ``User.mobile`` at portal registration (M19.9 sync bug). A no-op for
    # callers (like ``whatsapp_identity_service``) that already normalize
    # before calling.
    user = (
        await db.execute(select(User).where(User.mobile == normalize_mobile_for_matching(phone)))
    ).scalar_one_or_none()
    if user is None:
        return []
    own_patients = (
        await db.execute(
            select(Patient)
            .where(Patient.user_id == user.id)
            .order_by(Patient.created_at.asc())
        )
    ).scalars().all()
    dependents = (
        await db.execute(
            select(Patient)
            .join(CaregiverRelationship, CaregiverRelationship.dependent_patient_id == Patient.id)
            .join(CaregiverProfile, CaregiverProfile.id == CaregiverRelationship.caregiver_profile_id)
            .where(
                CaregiverProfile.user_id == user.id,
                CaregiverRelationship.status == RelationshipStatus.active.value,
            )
            .order_by(Patient.created_at.asc())
        )
    ).scalars().all()
    seen = {p.id for p in own_patients}
    all_patients = list(own_patients) + [d for d in dependents if d.id not in seen]
    return [
        {"id": str(p.id), "name": p.full_name, "age": _compute_age(p.date_of_birth)}
        for p in all_patients
    ]


async def verify_and_roster(phone: str, otp: str, redis, db: AsyncSession) -> dict:
    """Verify the OTP, mark the phone verified, and return its patient roster.

    Raises ``ValueError`` on a bad/expired OTP (router → 400).
    """
    phone = phone.strip()
    ok = await auth_service.verify_otp_only(phone, (otp or "").strip(), redis)
    if not ok:
        raise ValueError("Invalid or expired code. Please resend and try again.")
    await redis.setex(_verify_key(phone), settings.BOOKING_VERIFY_TTL, "1")
    patients = await roster(phone, db)
    log.info("booking_phone_verified", phone=phone[-4:].rjust(len(phone), "*"),
             patients=len(patients))
    return {"verified": True, "patients": patients}


async def is_phone_verified(phone: str, redis) -> bool:
    return bool(await redis.get(_verify_key(phone)))


async def resolve_online_patient(
    db: AsyncSession,
    *,
    phone: str,
    patient_id: UUID | None,
    new_patient_name: str | None,
    new_patient_dob: date_cls | None,
) -> Patient:
    """Resolve the Patient an online (guest) booking is for.

    Phone must already be verified by the caller. Either an existing
    ``patient_id`` that belongs to this phone (owned directly, or an active
    caregiver-linked dependent — same two sources ``roster()`` draws from),
    or a new ``name`` (+ optional DOB) which auto-creates a claimable
    profile under the phone's account.

    Raises ``ValueError`` for missing/invalid input (router → 400).
    """
    # Normalize before matching (and before creating a new User below) so a
    # guest phone in a non-canonical format (country code, spacing, etc.)
    # still links to an existing portal account instead of spawning an
    # orphan Patient (M19.9 sync bug).
    phone = normalize_mobile_for_matching(phone)
    user = (
        await db.execute(select(User).where(User.mobile == phone))
    ).scalar_one_or_none()

    if patient_id is not None:
        if user is None:
            raise ValueError("No patients are registered under this number.")
        patient = (
            await db.execute(
                select(Patient).where(
                    Patient.id == patient_id, Patient.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if patient is None:
            patient = (
                await db.execute(
                    select(Patient)
                    .join(CaregiverRelationship, CaregiverRelationship.dependent_patient_id == Patient.id)
                    .join(CaregiverProfile, CaregiverProfile.id == CaregiverRelationship.caregiver_profile_id)
                    .where(
                        Patient.id == patient_id,
                        CaregiverProfile.user_id == user.id,
                        CaregiverRelationship.status == RelationshipStatus.active.value,
                    )
                )
            ).scalar_one_or_none()
        if patient is None:
            raise ValueError("That patient isn't registered under this number.")
        return patient

    # New patient → name required (DOB optional but recommended).
    if not new_patient_name or not new_patient_name.strip():
        raise ValueError("Select a patient or add a new one with their name.")
    if user is None:
        assert_mobile_not_protected(phone)
        user = User(mobile=phone, role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()
    patient = Patient(
        user_id=user.id,
        full_name=new_patient_name.strip(),
        date_of_birth=new_patient_dob,
        ai_health_score=75,
        ai_score_delta=0,
    )
    db.add(patient)
    await db.flush()
    log.info("booking_patient_registered", patient_id=str(patient.id))
    return patient

"""Blood Bank — donor registry + eligibility (Phase 1).

Vendor-agnostic business logic for the donor side of the blood bank: register
donors, search the registry, defer/reinstate, and compute donation
eligibility. No FastAPI imports — the router maps domain errors
(``ValueError`` → 400, ``LookupError`` → 404) to HTTP.

Eligibility rules (Indian National Blood Transfusion Council guidance):
    - Donor status must be ``active`` (not deferred/blacklisted).
    - A temporary deferral blocks until ``deferred_until``.
    - Age 18–65 (when DOB known); weight ≥ 45 kg (when known).
    - Inter-donation interval: 90 days (male) / 120 days (female) from
      ``last_donation_date``.

Audit: every mutation appends an append-only ``audit_logs`` row (UUIDs only,
no donor PII in the log line) — these routes live outside ``/api/patients/*``
so the middleware does not cover them.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.blood_bank import (
    BloodDonor,
    DeferralType,
    DonorStatus,
    Gender,
)

log = structlog.get_logger()

# DPDP consent policy version pinned at donor registration (mirrors the
# patient registration version in app/schemas/patient.py).
DONOR_CONSENT_POLICY_VERSION = "2026-05-v1"

# Inter-donation interval in days, by gender. Unknown gender uses the
# stricter (longer) interval to stay on the safe side.
_DONATION_INTERVAL_DAYS = {Gender.male: 90, Gender.female: 120}
_DEFAULT_INTERVAL_DAYS = 120

_MIN_AGE = 18
_MAX_AGE = 65
_MIN_WEIGHT_KG = 45


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Append an append-only audit row. Caller commits the same txn."""
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type="blood_donor",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


async def _next_donor_code(db: AsyncSession) -> str:
    """Generate the next human-readable donor code (``DNR-000001``)."""
    count = (await db.execute(select(func.count(BloodDonor.id)))).scalar_one()
    return f"DNR-{count + 1:06d}"


def _age(dob: Optional[date], on: Optional[date] = None) -> Optional[int]:
    if dob is None:
        return None
    ref = on or date.today()
    return ref.year - dob.year - ((ref.month, ref.day) < (dob.month, dob.day))


def compute_eligibility(donor: BloodDonor, *, today: Optional[date] = None) -> dict[str, Any]:
    """Return an eligibility verdict for a donor.

    Pure function (no DB) so it can be reused by the donation-collection guard.
    Returns ``{eligible, reasons, next_eligible_date}``.
    """
    today = today or date.today()
    reasons: list[str] = []
    next_eligible: Optional[date] = None

    if donor.status == DonorStatus.blacklisted:
        reasons.append("Donor is blacklisted")
    if donor.status == DonorStatus.deferred:
        if donor.deferral_type == DeferralType.permanent:
            reasons.append("Permanently deferred")
        elif donor.deferred_until and donor.deferred_until > today:
            reasons.append(f"Deferred until {donor.deferred_until.isoformat()}")
            next_eligible = donor.deferred_until

    age = _age(donor.date_of_birth, today)
    if age is not None and (age < _MIN_AGE or age > _MAX_AGE):
        reasons.append(f"Age {age} outside {_MIN_AGE}–{_MAX_AGE} years")

    if donor.weight_kg is not None and float(donor.weight_kg) < _MIN_WEIGHT_KG:
        reasons.append(f"Weight below {_MIN_WEIGHT_KG} kg minimum")

    if donor.last_donation_date is not None:
        interval = _DONATION_INTERVAL_DAYS.get(donor.gender, _DEFAULT_INTERVAL_DAYS)
        from datetime import timedelta

        ready = donor.last_donation_date + timedelta(days=interval)
        if ready > today:
            reasons.append(f"Last donation too recent; eligible from {ready.isoformat()}")
            # Surface the latest of the blocking dates.
            if next_eligible is None or ready > next_eligible:
                next_eligible = ready

    return {
        "eligible": not reasons,
        "reasons": reasons,
        "next_eligible_date": next_eligible,
    }


async def register_donor(
    db: AsyncSession,
    *,
    data: dict[str, Any],
    user_id: Optional[UUID] = None,
) -> BloodDonor:
    """Register a new blood donor.

    ``data`` mirrors :class:`app.schemas.blood_bank.DonorCreate`. Consent is
    pinned with the policy version + timestamp when granted (DPDP §6).
    """
    consent = bool(data.get("consent_data_processing"))
    donor = BloodDonor(
        donor_code=await _next_donor_code(db),
        patient_id=data.get("patient_id"),
        full_name=data["full_name"],
        blood_group=data.get("blood_group"),
        date_of_birth=data.get("date_of_birth"),
        gender=data.get("gender"),
        mobile=data.get("mobile"),
        email=data.get("email"),
        address_line1=data.get("address_line1"),
        city=data.get("city"),
        district=data.get("district"),
        state=data.get("state"),
        pincode=data.get("pincode"),
        occupation=data.get("occupation"),
        weight_kg=data.get("weight_kg"),
        last_donation_date=data.get("last_donation_date"),
        registered_hospital_id=data.get("registered_hospital_id"),
        status=DonorStatus.active,
        consent_data_processing=consent,
        consent_data_processing_at=_now() if consent else None,
        consent_policy_version=DONOR_CONSENT_POLICY_VERSION if consent else None,
        registered_by=user_id,
    )
    db.add(donor)
    await db.flush()
    _audit(
        db,
        user_id=user_id,
        action="blood_bank.donor.register",
        resource_id=donor.id,
        metadata={"donor_code": donor.donor_code},
    )
    await db.commit()
    log.info("blood_donor_registered", donor_id=str(donor.id), donor_code=donor.donor_code)
    return donor


async def get_patient_donor_card(
    db: AsyncSession, patient_id: UUID
) -> dict[str, Any]:
    """Patient-facing donor card for a linked patient (caregiver-aware caller).

    Returns ``{"is_donor": False}`` when the patient has no linked donor row.
    No PII beyond the patient's own donor record.
    """
    donor = (
        await db.execute(select(BloodDonor).where(BloodDonor.patient_id == patient_id))
    ).scalar_one_or_none()
    if donor is None:
        return {"is_donor": False}
    verdict = compute_eligibility(donor)
    return {
        "is_donor": True,
        "donor_code": donor.donor_code,
        "blood_group": donor.blood_group.value if donor.blood_group else None,
        "total_donations": donor.total_donations,
        "last_donation_date": donor.last_donation_date,
        "status": donor.status.value,
        "eligible": verdict["eligible"],
        "next_eligible_date": verdict["next_eligible_date"],
    }


async def get_donor(db: AsyncSession, donor_id: UUID) -> BloodDonor:
    donor = (
        await db.execute(select(BloodDonor).where(BloodDonor.id == donor_id))
    ).scalar_one_or_none()
    if donor is None:
        raise LookupError("Donor not found")
    return donor


async def list_donors(
    db: AsyncSession,
    *,
    q: Optional[str] = None,
    blood_group: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    size: int = 20,
) -> list[BloodDonor]:
    """Search the donor registry (newest first)."""
    stmt = select(BloodDonor)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(BloodDonor.full_name).like(like),
                func.lower(BloodDonor.donor_code).like(like),
                BloodDonor.mobile.like(f"%{q}%"),
            )
        )
    if blood_group:
        stmt = stmt.where(BloodDonor.blood_group == blood_group)
    if status:
        stmt = stmt.where(BloodDonor.status == status)
    stmt = stmt.order_by(BloodDonor.created_at.desc()).offset((page - 1) * size).limit(size)
    return list((await db.execute(stmt)).scalars().all())


async def update_donor(
    db: AsyncSession,
    *,
    donor_id: UUID,
    data: dict[str, Any],
    user_id: Optional[UUID] = None,
) -> BloodDonor:
    """Patch a donor profile. Only keys present in ``data`` are written."""
    donor = await get_donor(db, donor_id)
    for field in (
        "full_name", "blood_group", "date_of_birth", "gender", "mobile",
        "email", "address_line1", "city", "district", "state", "pincode",
        "occupation", "weight_kg",
    ):
        if field in data and data[field] is not None:
            setattr(donor, field, data[field])
    _audit(db, user_id=user_id, action="blood_bank.donor.update", resource_id=donor.id)
    await db.commit()
    return donor


async def set_deferral(
    db: AsyncSession,
    *,
    donor_id: UUID,
    action: str,
    deferral_type: DeferralType = DeferralType.temporary,
    reason: Optional[str] = None,
    deferred_until: Optional[date] = None,
    user_id: Optional[UUID] = None,
) -> BloodDonor:
    """Defer or reinstate a donor (NABH donor-deferral register).

    ``action`` = ``defer`` | ``reinstate``. A temporary deferral should carry a
    ``deferred_until`` date; a permanent deferral blacklists the donor.
    """
    donor = await get_donor(db, donor_id)
    if action == "defer":
        if deferral_type == DeferralType.permanent:
            donor.status = DonorStatus.blacklisted
            donor.deferral_type = DeferralType.permanent
            donor.deferred_until = None
        else:
            if deferred_until is None:
                raise ValueError("Temporary deferral requires deferred_until")
            donor.status = DonorStatus.deferred
            donor.deferral_type = DeferralType.temporary
            donor.deferred_until = deferred_until
        donor.deferral_reason = reason
    elif action == "reinstate":
        donor.status = DonorStatus.active
        donor.deferral_type = DeferralType.none
        donor.deferral_reason = None
        donor.deferred_until = None
    else:
        raise ValueError("action must be 'defer' or 'reinstate'")

    _audit(
        db,
        user_id=user_id,
        action=f"blood_bank.donor.{action}",
        resource_id=donor.id,
        metadata={"deferral_type": donor.deferral_type.value, "reason": reason},
    )
    await db.commit()
    log.info("blood_donor_deferral", donor_id=str(donor.id), action=action)
    return donor

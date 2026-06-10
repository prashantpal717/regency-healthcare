"""IPD bed-management & admission service — the in-patient business logic.

Owns the admission and bed-occupancy lifecycle so every portal (nurse,
doctor, billing, front-desk) shares one source of truth:

    admit → (assign / transfer bed) → discharge

Design (per ``services/CLAUDE.md``):
- Routers stay thin; all rules live here.
- Domain errors are raised as ``ValueError`` (→ HTTP 400) and ``LookupError``
  (→ HTTP 404); the router maps them. No HTTP types leak into this module.
- Audit rows are written by ``AuditMiddleware`` on the mutating route — no
  explicit audit calls here.

Bed-occupancy invariant: a bed is ``occupied`` for exactly the lifetime of an
``admitted`` admission. Discharge / transfer always releases the prior bed, so
a bed can never be double-booked.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import Admission, AdmissionStatus, Bed, BedStatus, Ward
from app.models.doctor import Doctor
from app.models.patient import Patient


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _age(dob: Optional[date]) -> Optional[int]:
    """Whole-year age from a date of birth; ``None`` when DOB is unknown."""
    if dob is None:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _gender_code(gender: Any) -> Optional[str]:
    """Map the patient ``Gender`` enum to the single-letter portal code."""
    if gender is None:
        return None
    raw = getattr(gender, "value", gender)
    return {"male": "M", "female": "F", "other": "O"}.get(str(raw), None)


# ── Wards & beds ─────────────────────────────────────────────────────────────

async def list_wards(db: AsyncSession, *, hospital_id: UUID | None = None) -> list[dict[str, Any]]:
    """Return active wards (optionally scoped to a hospital) with bed counts."""
    stmt = select(Ward).where(Ward.is_active.is_(True))
    if hospital_id is not None:
        stmt = stmt.where(Ward.hospital_id == hospital_id)
    stmt = stmt.order_by(Ward.code)
    wards = (await db.execute(stmt)).scalars().all()
    return [await _ward_dict(db, w) for w in wards]


async def _ward_dict(db: AsyncSession, ward: Ward) -> dict[str, Any]:
    counts = (
        await db.execute(
            select(Bed.status, func.count())
            .where(Bed.ward_id == ward.id, Bed.is_active.is_(True))
            .group_by(Bed.status)
        )
    ).all()
    by_status = {str(getattr(s, "value", s)): n for s, n in counts}
    total = sum(by_status.values())
    occupied = by_status.get(BedStatus.occupied.value, 0)
    vacant = by_status.get(BedStatus.vacant.value, 0)
    return {
        "id": ward.id,
        "hospital_id": ward.hospital_id,
        "code": ward.code,
        "name_en": ward.name_en,
        "name_hi": ward.name_hi,
        "ward_type": ward.ward_type.value,
        "floor": ward.floor,
        "is_active": ward.is_active,
        "total_beds": total,
        "occupied_beds": occupied,
        "vacant_beds": vacant,
    }


async def list_beds(
    db: AsyncSession,
    *,
    ward_id: UUID | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """Return beds, optionally filtered by ward and/or occupancy status."""
    stmt = select(Bed, Ward).join(Ward, Bed.ward_id == Ward.id).where(Bed.is_active.is_(True))
    if ward_id is not None:
        stmt = stmt.where(Bed.ward_id == ward_id)
    if status is not None:
        stmt = stmt.where(Bed.status == status)
    stmt = stmt.order_by(Ward.code, Bed.bed_number)
    rows = (await db.execute(stmt)).all()
    return [_bed_dict(bed, ward) for bed, ward in rows]


def _bed_dict(bed: Bed, ward: Ward | None = None) -> dict[str, Any]:
    return {
        "id": bed.id,
        "ward_id": bed.ward_id,
        "ward_code": ward.code if ward else None,
        "ward_name": ward.name_en if ward else None,
        "bed_number": bed.bed_number,
        "status": bed.status.value,
        "is_active": bed.is_active,
    }


async def bed_board(db: AsyncSession, *, hospital_id: UUID | None = None) -> list[dict[str, Any]]:
    """Return every ward with its beds nested — the ward/bed board view."""
    stmt = select(Ward).where(Ward.is_active.is_(True))
    if hospital_id is not None:
        stmt = stmt.where(Ward.hospital_id == hospital_id)
    wards = (await db.execute(stmt.order_by(Ward.code))).scalars().all()
    board: list[dict[str, Any]] = []
    for ward in wards:
        beds = (
            await db.execute(
                select(Bed)
                .where(Bed.ward_id == ward.id, Bed.is_active.is_(True))
                .order_by(Bed.bed_number)
            )
        ).scalars().all()
        board.append(
            {"ward": await _ward_dict(db, ward), "beds": [_bed_dict(b, ward) for b in beds]}
        )
    return board


# ── Admissions ───────────────────────────────────────────────────────────────

async def _admission_dict(db: AsyncSession, adm: Admission) -> dict[str, Any]:
    patient = await db.get(Patient, adm.patient_id)
    doctor = await db.get(Doctor, adm.attending_doctor_id) if adm.attending_doctor_id else None
    bed = await db.get(Bed, adm.bed_id) if adm.bed_id else None
    ward = await db.get(Ward, bed.ward_id) if bed else None
    return {
        "id": adm.id,
        "patient_id": adm.patient_id,
        "patient_name": patient.full_name if patient else "Unknown",
        "patient_age": _age(patient.date_of_birth) if patient else None,
        "patient_gender": _gender_code(patient.gender) if patient else None,
        "attending_doctor_id": adm.attending_doctor_id,
        "doctor_name": doctor.full_name if doctor else None,
        "ward_id": ward.id if ward else None,
        "ward_name": ward.name_en if ward else None,
        "bed_id": adm.bed_id,
        "bed_number": bed.bed_number if bed else None,
        "status": adm.status.value,
        "admission_diagnosis": adm.admission_diagnosis,
        "admitted_at": adm.admitted_at,
        "discharged_at": adm.discharged_at,
        "encounter_id": adm.encounter_id,
        "billing_account_id": adm.billing_account_id,
    }


async def list_admissions(
    db: AsyncSession,
    *,
    status: str | None = None,
    hospital_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """List admissions, newest first; filterable by status and hospital."""
    stmt = select(Admission)
    if status is not None:
        stmt = stmt.where(Admission.status == status)
    if hospital_id is not None:
        stmt = stmt.where(Admission.hospital_id == hospital_id)
    rows = (await db.execute(stmt.order_by(Admission.admitted_at.desc()))).scalars().all()
    return [await _admission_dict(db, a) for a in rows]


async def get_admission(db: AsyncSession, admission_id: UUID) -> dict[str, Any]:
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    return await _admission_dict(db, adm)


async def _claim_bed(db: AsyncSession, bed_id: UUID) -> Bed:
    """Validate a bed is bookable and flip it to ``occupied``."""
    bed = await db.get(Bed, bed_id)
    if bed is None:
        raise LookupError("Bed not found")
    if not bed.is_active:
        raise ValueError("Bed is out of service")
    if bed.status == BedStatus.occupied:
        raise ValueError("Bed is already occupied")
    if bed.status == BedStatus.blocked:
        raise ValueError("Bed is blocked")
    bed.status = BedStatus.occupied
    return bed


async def create_admission(
    db: AsyncSession,
    *,
    patient_id: UUID,
    bed_id: UUID | None = None,
    attending_doctor_id: UUID | None = None,
    hospital_id: UUID | None = None,
    admission_diagnosis: str | None = None,
    encounter_id: UUID | None = None,
    billing_account_id: UUID | None = None,
    created_by: UUID | None = None,
) -> dict[str, Any]:
    """Admit a patient, optionally claiming a bed.

    Raises:
        LookupError: Patient or bed not found.
        ValueError: Bed is not bookable (occupied / blocked / inactive).
    """
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise LookupError("Patient not found")

    bed = await _claim_bed(db, bed_id) if bed_id is not None else None
    # Default the hospital from the chosen bed's ward when not supplied.
    if hospital_id is None and bed is not None:
        ward = await db.get(Ward, bed.ward_id)
        hospital_id = ward.hospital_id if ward else None

    adm = Admission(
        patient_id=patient_id,
        hospital_id=hospital_id,
        bed_id=bed.id if bed else None,
        attending_doctor_id=attending_doctor_id,
        admission_diagnosis=admission_diagnosis,
        encounter_id=encounter_id,
        billing_account_id=billing_account_id,
        status=AdmissionStatus.admitted,
        admitted_at=_now(),
        created_by=created_by,
    )
    db.add(adm)
    await db.flush()
    return await _admission_dict(db, adm)


async def transfer_admission(
    db: AsyncSession, admission_id: UUID, *, new_bed_id: UUID
) -> dict[str, Any]:
    """Move an admitted patient to a new bed, releasing the old one."""
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    if adm.status != AdmissionStatus.admitted:
        raise ValueError("Only admitted patients can be transferred")
    if adm.bed_id == new_bed_id:
        raise ValueError("Patient is already in this bed")

    new_bed = await _claim_bed(db, new_bed_id)
    if adm.bed_id is not None:
        old_bed = await db.get(Bed, adm.bed_id)
        if old_bed is not None:
            old_bed.status = BedStatus.cleaning
    adm.bed_id = new_bed.id
    await db.flush()
    return await _admission_dict(db, adm)


async def discharge_admission(
    db: AsyncSession,
    admission_id: UUID,
    *,
    free_bed_to: str = "cleaning",
) -> dict[str, Any]:
    """Discharge an admitted patient and release their bed.

    ``free_bed_to`` is ``cleaning`` (turnover) or ``vacant`` (re-bookable now).

    Raises:
        LookupError: Admission not found.
        ValueError: Admission is not in the ``admitted`` state.
    """
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    if adm.status != AdmissionStatus.admitted:
        raise ValueError("Admission is not active")

    target = BedStatus.vacant if free_bed_to == "vacant" else BedStatus.cleaning
    if adm.bed_id is not None:
        bed = await db.get(Bed, adm.bed_id)
        if bed is not None:
            bed.status = target
    adm.status = AdmissionStatus.discharged
    adm.discharged_at = _now()
    await db.flush()
    return await _admission_dict(db, adm)

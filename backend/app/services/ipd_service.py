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

from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import (
    Admission,
    AdmissionSource,
    AdmissionStatus,
    AdmissionType,
    Bed,
    BedAssignment,
    BedClassTariff,
    BedStatus,
    DischargeSummary,
    DischargeSummaryStatus,
    DischargeType,
    PayerMode,
    Ward,
)
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.services import ipd_attendant_whatsapp_service, ipd_housekeeping_service


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _to_enum(cls: type, value: Any) -> Any:
    """Coerce a plain string (from a schema/router) or an enum member to
    ``cls``. Enum members here are all ``str`` mixins whose name == value,
    so this is a defensive normalisation, not a remapping."""
    if value is None or isinstance(value, cls):
        return value
    return cls(value)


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
        "bed_class": bed.bed_class.value if bed.bed_class else None,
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
        "admission_no": adm.admission_no,
        "admission_type": adm.admission_type.value if adm.admission_type else None,
        "admission_source": adm.admission_source.value if adm.admission_source else None,
        "payer_mode": adm.payer_mode.value if adm.payer_mode else None,
        "expected_discharge_at": adm.expected_discharge_at,
        "attendant": adm.attendant,
        "discharge_type": adm.discharge_type.value if adm.discharge_type else None,
        "discharge_notes": adm.discharge_notes,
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


async def _next_admission_no(db: AsyncSession, hospital_id: UUID) -> str:
    """Generate ``RGY-IPD-<YY>-<5-digit-seq>``, sequenced per hospital per year."""
    year = date.today().strftime("%y")
    prefix = f"RGY-IPD-{year}-"
    count = (
        await db.scalar(
            select(func.count(Admission.id)).where(
                Admission.hospital_id == hospital_id,
                Admission.admission_no.like(f"{prefix}%"),
            )
        )
        or 0
    )
    return f"{prefix}{count + 1:05d}"


async def _resolve_bed_tariff(
    db: AsyncSession, hospital_id: UUID | None, bed_class: Any
) -> UUID | None:
    """Look up the priced tariff mapped to a hospital's bed class (G4)."""
    if hospital_id is None or bed_class is None:
        return None
    row = (
        await db.execute(
            select(BedClassTariff).where(
                BedClassTariff.hospital_id == hospital_id,
                BedClassTariff.bed_class == bed_class,
            )
        )
    ).scalar_one_or_none()
    return row.tariff_id if row else None


async def _open_bed_assignment(
    db: AsyncSession,
    *,
    admission_id: UUID,
    bed: Bed,
    hospital_id: UUID | None,
    reason: str | None,
    assigned_by: UUID | None,
) -> None:
    """Write the ADT ledger row (G2) for a newly claimed bed."""
    tariff_id = await _resolve_bed_tariff(db, hospital_id, bed.bed_class)
    db.add(
        BedAssignment(
            admission_id=admission_id,
            bed_id=bed.id,
            bed_class=bed.bed_class,
            tariff_item_id=tariff_id,
            assigned_at=_now(),
            reason=reason,
            assigned_by=assigned_by,
        )
    )


async def _close_bed_assignment(db: AsyncSession, admission_id: UUID) -> None:
    """Close the currently-open ADT ledger row for an admission, if any."""
    open_row = (
        await db.execute(
            select(BedAssignment).where(
                BedAssignment.admission_id == admission_id,
                BedAssignment.released_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if open_row is not None:
        open_row.released_at = _now()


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
    admission_type: Any = None,
    admission_source: Any = None,
    payer_mode: Any = None,
    expected_discharge_at: datetime | None = None,
    attendant: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Admit a patient, optionally claiming a bed.

    ``admission_type``/``admission_source``/``payer_mode`` accept either the
    corresponding enum or its string value — callers (routers, the
    admit-wizard service) pass whichever they already have on hand.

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

    admission_no = await _next_admission_no(db, hospital_id) if hospital_id else None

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
        admission_no=admission_no,
        admission_type=_to_enum(AdmissionType, admission_type),
        admission_source=_to_enum(AdmissionSource, admission_source),
        payer_mode=_to_enum(PayerMode, payer_mode),
        expected_discharge_at=expected_discharge_at,
        attendant=attendant,
    )
    db.add(adm)
    await db.flush()

    if bed is not None:
        await _open_bed_assignment(
            db,
            admission_id=adm.id,
            bed=bed,
            hospital_id=hospital_id,
            reason="admission",
            assigned_by=created_by,
        )
        await db.flush()

    result = await _admission_dict(db, adm)
    await ipd_attendant_whatsapp_service.notify_admit_confirmed(
        db,
        attendant=result.get("attendant"),
        admission_no=result.get("admission_no"),
        ward_name=result.get("ward_name"),
        bed_number=result.get("bed_number"),
    )
    return result


async def set_expected_discharge(
    db: AsyncSession, admission_id: UUID, expected_discharge_at: datetime
) -> dict[str, Any]:
    """Doctor sets/updates the expected discharge date (EDD).

    Raises:
        LookupError: Admission not found.
    """
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    adm.expected_discharge_at = expected_discharge_at
    await db.flush()
    return await _admission_dict(db, adm)


async def transfer_admission(
    db: AsyncSession,
    admission_id: UUID,
    *,
    new_bed_id: UUID,
    reason: str | None = None,
    transferred_by: UUID | None = None,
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
            await db.flush()
            await ipd_housekeeping_service.dispatch_task(
                db, bed_id=old_bed.id, admission_id=adm.id
            )
    await _close_bed_assignment(db, adm.id)
    adm.bed_id = new_bed.id
    await db.flush()

    await _open_bed_assignment(
        db,
        admission_id=adm.id,
        bed=new_bed,
        hospital_id=adm.hospital_id,
        reason=reason or "transfer",
        assigned_by=transferred_by,
    )
    await db.flush()
    result = await _admission_dict(db, adm)
    await ipd_attendant_whatsapp_service.notify_transfer(
        db,
        attendant=result.get("attendant"),
        admission_no=result.get("admission_no"),
        ward_name=result.get("ward_name"),
        bed_number=result.get("bed_number"),
    )
    return result


async def discharge_admission(
    db: AsyncSession,
    admission_id: UUID,
    *,
    free_bed_to: str = "cleaning",
    discharge_type: Any = None,
    discharge_notes: str | None = None,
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
            if target == BedStatus.cleaning:
                await db.flush()
                await ipd_housekeeping_service.dispatch_task(
                    db, bed_id=bed.id, admission_id=adm.id
                )
    await _close_bed_assignment(db, adm.id)
    adm.status = AdmissionStatus.discharged
    adm.discharged_at = _now()
    if discharge_type is not None:
        adm.discharge_type = _to_enum(DischargeType, discharge_type)
    if discharge_notes is not None:
        adm.discharge_notes = discharge_notes
    await db.flush()
    return await _admission_dict(db, adm)


# ── Patient-portal admission card (Phase 3) ─────────────────────────────────

async def patient_admission_card(db: AsyncSession, patient_id: UUID) -> dict[str, Any] | None:
    """"My admission" card for the patient portal.

    Prefers the patient's active stay; if none, falls back to the most
    recently discharged admission within the last 14 days so the patient
    still sees their signed discharge summary post-HITL. Returns ``None``
    when neither applies (nothing to show — not an error).
    """
    admissions = (
        await db.execute(
            select(Admission)
            .where(Admission.patient_id == patient_id)
            .order_by(Admission.admitted_at.desc())
        )
    ).scalars().all()

    admission = next((a for a in admissions if a.status == AdmissionStatus.admitted), None)
    if admission is None:
        cutoff = _now() - timedelta(days=14)
        admission = next(
            (a for a in admissions if a.discharged_at is not None and a.discharged_at >= cutoff),
            None,
        )
    if admission is None:
        return None

    doctor = (
        await db.get(Doctor, admission.attending_doctor_id)
        if admission.attending_doctor_id
        else None
    )
    bed = await db.get(Bed, admission.bed_id) if admission.bed_id else None
    ward = await db.get(Ward, bed.ward_id) if bed else None

    end = admission.discharged_at or _now()
    day_count = max(1, (end - admission.admitted_at).days + 1)

    summary_text = None
    summary = (
        await db.execute(
            select(DischargeSummary).where(DischargeSummary.admission_id == admission.id)
        )
    ).scalar_one_or_none()
    if summary is not None and summary.status == DischargeSummaryStatus.accepted:
        summary_text = summary.final_text

    return {
        "admission_id": admission.id,
        "status": admission.status.value,
        "ward_name": ward.name_en if ward else None,
        "bed_number": bed.bed_number if bed else None,
        "doctor_name": doctor.full_name if doctor else None,
        "admitted_at": admission.admitted_at,
        "discharged_at": admission.discharged_at,
        "day_count": day_count,
        "billing_account_id": admission.billing_account_id,
        "discharge_summary_final_text": summary_text,
    }

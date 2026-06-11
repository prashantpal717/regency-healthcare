"""Nurse portal service — bedside ward overview & vitals recording (Phase 1).

Builds the nurse dashboard from the shared IPD ``admissions`` source of truth
(Phase 0) joined with the latest ``vitals`` reading per patient, and records new
nurse-entered vitals into the existing ``vitals`` table with
``recorded_by="nurse"`` — so a reading entered at the bedside immediately
surfaces in the doctor's IPD canvas.

Design (per ``services/CLAUDE.md``):
- Routers stay thin; all rules live here.
- Domain errors are raised as ``ValueError`` (→ 400) / ``LookupError`` (→ 404).
- Audit rows are written by ``AuditMiddleware`` on the mutating route.

Vitals cadence: a patient's vitals are "overdue" when the most recent reading
is older than the ward's monitoring interval (ICU = 2h, others = 4h), or when
no reading exists at all.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.ipd import Admission, AdmissionStatus, Bed, Ward, WardType
from app.models.patient import Patient, RecordedBy, Vital

# Ward-type monitoring cadence (hours) before a vitals reading is "overdue".
_CADENCE_HOURS: dict[WardType, int] = {
    WardType.icu: 2,
    WardType.emergency: 2,
}
_DEFAULT_CADENCE_HOURS = 4


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _age(dob: date | None) -> int:
    if dob is None:
        return 0
    today = date.today()
    return max(today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)), 0)


def _gender_code(gender: Any) -> str:
    raw = getattr(gender, "value", gender)
    return {"male": "M", "female": "F", "other": "O"}.get(str(raw), "O")


def _c_to_f(celsius: Decimal | float | None) -> float | None:
    if celsius is None:
        return None
    return round(float(celsius) * 9 / 5 + 32, 1)


def _f_to_c(fahrenheit: float | None) -> Decimal | None:
    if fahrenheit is None:
        return None
    return Decimal(str(round((fahrenheit - 32) * 5 / 9, 1)))


def _bp_str(systolic: int | None, diastolic: int | None) -> str | None:
    if systolic is None and diastolic is None:
        return None
    return f"{systolic or '–'}/{diastolic or '–'}"


def _parse_bp(bp: str | None) -> tuple[int | None, int | None]:
    """Parse a "120/80" string into (systolic, diastolic); tolerant of blanks."""
    if not bp or "/" not in bp:
        return None, None
    lhs, rhs = bp.split("/", 1)
    def _num(s: str) -> int | None:
        s = s.strip()
        return int(s) if s.isdigit() else None
    return _num(lhs), _num(rhs)


def _is_overdue(ward_type: WardType | None, last_recorded_at: datetime | None) -> bool:
    if last_recorded_at is None:
        return True
    cadence = (
        _CADENCE_HOURS.get(ward_type, _DEFAULT_CADENCE_HOURS)
        if ward_type
        else _DEFAULT_CADENCE_HOURS
    )
    recorded = last_recorded_at
    if recorded.tzinfo is None:
        recorded = recorded.replace(tzinfo=timezone.utc)
    return recorded < _now() - timedelta(hours=cadence)


async def _latest_vital(db: AsyncSession, patient_id: UUID) -> Vital | None:
    return (
        await db.execute(
            select(Vital)
            .where(Vital.patient_id == patient_id)
            .order_by(Vital.recorded_at.desc())
            .limit(1)
        )
    ).scalars().first()


async def _ward_patient_dict(db: AsyncSession, adm: Admission) -> tuple[dict[str, Any], bool]:
    """Build one ward-board row and whether its vitals are overdue."""
    patient = await db.get(Patient, adm.patient_id)
    doctor = await db.get(Doctor, adm.attending_doctor_id) if adm.attending_doctor_id else None
    bed = await db.get(Bed, adm.bed_id) if adm.bed_id else None
    ward = await db.get(Ward, bed.ward_id) if bed else None
    vital = await _latest_vital(db, adm.patient_id)

    overdue = _is_overdue(ward.ward_type if ward else None, vital.recorded_at if vital else None)
    last_vitals = None
    if vital is not None:
        last_vitals = {
            "bp": _bp_str(vital.bp_systolic, vital.bp_diastolic),
            "hr": vital.heart_rate,
            "spo2": vital.spo2,
            "temp": _c_to_f(vital.temperature_c),
            "recorded_at": vital.recorded_at.isoformat(),
        }

    return (
        {
            "id": str(adm.id),
            "patient_id": str(adm.patient_id),
            "patient_name": patient.full_name if patient else "Unknown",
            "age": _age(patient.date_of_birth) if patient else 0,
            "gender": _gender_code(patient.gender) if patient else "O",
            "bed": bed.bed_number if bed else "—",
            "ward": ward.name_en if ward else "—",
            "admitted_at": adm.admitted_at.isoformat(),
            "diagnosis": adm.admission_diagnosis or "",
            "doctor_name": doctor.full_name if doctor else "—",
            "last_vitals": last_vitals,
            "vitals_overdue": overdue,
        },
        overdue,
    )


async def get_dashboard(db: AsyncSession, *, hospital_id: UUID | None = None) -> dict[str, Any]:
    """Aggregate the nurse ward dashboard from admitted in-patients.

    Tasks are empty until Phase 2 (the nursing-task engine); ``tasks_pending``
    and ``discharges_ready`` therefore read 0 for now.
    """
    stmt = select(Admission).where(Admission.status == AdmissionStatus.admitted)
    if hospital_id is not None:
        stmt = stmt.where(Admission.hospital_id == hospital_id)
    admissions = (await db.execute(stmt.order_by(Admission.admitted_at.desc()))).scalars().all()

    ward_patients: list[dict[str, Any]] = []
    overdue_count = 0
    for adm in admissions:
        row, overdue = await _ward_patient_dict(db, adm)
        ward_patients.append(row)
        if overdue:
            overdue_count += 1

    # Phase 2 — real nursing tasks now feed the dashboard.
    from app.services import nurse_task_service

    tasks, tasks_pending = await nurse_task_service.dashboard_tasks(db, hospital_id=hospital_id)

    return {
        "patients_assigned": len(admissions),
        "vitals_overdue": overdue_count,
        "tasks_pending": tasks_pending,
        "discharges_ready": 0,
        "ward_patients": ward_patients,
        "tasks": tasks,
    }


async def get_admission_detail(db: AsyncSession, admission_id: UUID) -> dict[str, Any]:
    """Ward-board row for one admission plus its recent vitals history."""
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    row, _ = await _ward_patient_dict(db, adm)

    history = (
        await db.execute(
            select(Vital)
            .where(Vital.patient_id == adm.patient_id)
            .order_by(Vital.recorded_at.desc())
            .limit(20)
        )
    ).scalars().all()
    row["vitals_history"] = [
        {
            "id": str(v.id),
            "recorded_at": v.recorded_at.isoformat(),
            "bp": _bp_str(v.bp_systolic, v.bp_diastolic),
            "hr": v.heart_rate,
            "spo2": v.spo2,
            "temp": _c_to_f(v.temperature_c),
            "blood_sugar": v.blood_sugar,
            "weight_kg": float(v.weight_kg) if v.weight_kg is not None else None,
            "notes": v.notes,
            "recorded_by": v.recorded_by.value if v.recorded_by else None,
        }
        for v in history
    ]
    return row


async def record_vitals(
    db: AsyncSession,
    admission_id: UUID,
    *,
    bp: str | None = None,
    hr: int | None = None,
    spo2: int | None = None,
    temp: float | None = None,
    sugar: int | None = None,
    weight: float | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Record a nurse-entered vitals reading for an admitted patient.

    Writes a ``vitals`` row with ``recorded_by=nurse``; the reading immediately
    surfaces in the doctor's IPD canvas (shared ``vitals`` table).

    Raises:
        LookupError: Admission not found.
        ValueError: No measurement supplied.
    """
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")

    systolic, diastolic = _parse_bp(bp)
    if all(v is None for v in (systolic, diastolic, hr, spo2, temp, sugar, weight)):
        raise ValueError("At least one vital measurement is required")

    vital = Vital(
        patient_id=adm.patient_id,
        recorded_at=_now(),
        bp_systolic=systolic,
        bp_diastolic=diastolic,
        heart_rate=hr,
        spo2=spo2,
        temperature_c=_f_to_c(temp),
        blood_sugar=sugar,
        weight_kg=Decimal(str(weight)) if weight is not None else None,
        notes=notes,
        recorded_by=RecordedBy.nurse,
    )
    db.add(vital)
    await db.flush()
    return {
        "id": str(vital.id),
        "recorded_at": vital.recorded_at.isoformat(),
        "bp": _bp_str(systolic, diastolic),
        "hr": hr,
        "spo2": spo2,
        "temp": _c_to_f(vital.temperature_c),
        "blood_sugar": sugar,
        "weight_kg": weight,
        "notes": notes,
        "recorded_by": RecordedBy.nurse.value,
    }

"""Medication Administration Record (MAR) service — nurse-portal Phase 3.

Turns a patient's active medications into a timed, signable schedule:

    active Medication rows ──(frequency parser)──▶ scheduled doses ──▶ nurse
    signs each off (given / held / missed) ── closing the dispensed→administered gap.

The schedule is generated **on demand** for a given day and is **idempotent**
(unique on ``(medication_id, scheduled_at)``), so repeatedly opening the MAR
never duplicates doses.

Design (``services/CLAUDE.md``): vendor-agnostic, domain errors as
``ValueError`` (→400) / ``LookupError`` (→404); audit via ``AuditMiddleware``.
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, time, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import Admission, AdmissionStatus, Bed, Ward
from app.models.medication import Medication, MedicationStatus
from app.models.nursing import MARStatus, MedicationAdministration
from app.models.patient import Patient

# Default clock times (24h) for each dose-count-per-day. Hours are UTC for
# storage consistency; the UI renders them in the viewer's locale.
_SLOTS_BY_COUNT: dict[int, list[time]] = {
    1: [time(9, 0)],
    2: [time(8, 0), time(20, 0)],
    3: [time(8, 0), time(14, 0), time(20, 0)],
    4: [time(6, 0), time(12, 0), time(18, 0), time(0, 0)],
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _naive_utc(value: datetime) -> datetime:
    """Normalise to naive-UTC so aware (our writes) and naive (SQLite reads)
    datetimes compare equal — the basis of idempotent schedule generation."""
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc)
    return value.replace(tzinfo=None)


def _slots_for_frequency(freq: str) -> list[time]:
    """Map a free-text frequency to its daily dose times.

    Handles the common Indian-Rx shorthand (OD/BD/TDS/QID/HS/q6h…) and English
    phrases. PRN / SOS doses are not auto-scheduled (return empty). Unknown
    strings default to once daily.
    """
    f = freq.lower().strip()
    if any(k in f for k in ("prn", "sos", "as needed", "as required")):
        return []
    if any(k in f for k in ("q6h", "every 6", "6 hour", "6-hour", "qid", "four times")):
        return _SLOTS_BY_COUNT[4]
    if any(k in f for k in ("q8h", "every 8", "8 hour", "8-hour", "tds", "tid", "three times", "thrice")):  # noqa: E501
        return _SLOTS_BY_COUNT[3]
    if any(k in f for k in ("q12h", "every 12", "12 hour", "bd", "bid", "twice", "two times")):
        return _SLOTS_BY_COUNT[2]
    if any(k in f for k in ("hs", "bedtime", "at night", "nightly")):
        return [time(21, 0)]
    # od / once daily / qd / 1-0-0 / unknown → once.
    return _SLOTS_BY_COUNT[1]


async def _active_meds(db: AsyncSession, patient_id: UUID, on_day: date_cls) -> list[Medication]:
    meds = (
        await db.execute(
            select(Medication).where(
                Medication.patient_id == patient_id,
                Medication.status == MedicationStatus.active,
            )
        )
    ).scalars().all()
    # Respect a med's validity window if set.
    return [
        m for m in meds
        if (m.valid_until is None or m.valid_until >= on_day)
        and (m.prescribed_at is None or m.prescribed_at <= on_day)
    ]


async def ensure_schedule(
    db: AsyncSession, admission: Admission, on_day: date_cls
) -> list[MedicationAdministration]:
    """Create any missing dose rows for an admission on ``on_day`` (idempotent).

    Returns all administration rows for that admission/day, newest schedule
    first by time.
    """
    meds = await _active_meds(db, admission.patient_id, on_day)

    # Fetch all of this admission's doses and filter to the target day in
    # Python — robust to SQLite storing tz-aware columns as naive strings.
    all_rows = (
        await db.execute(
            select(MedicationAdministration).where(
                MedicationAdministration.admission_id == admission.id
            )
        )
    ).scalars().all()
    existing = [a for a in all_rows if _naive_utc(a.scheduled_at).date() == on_day]
    seen = {(a.medication_id, _naive_utc(a.scheduled_at)) for a in existing}

    created: list[MedicationAdministration] = []
    for med in meds:
        for slot in _slots_for_frequency(med.frequency):
            scheduled_at = datetime.combine(on_day, slot, tzinfo=timezone.utc)
            if (med.id, _naive_utc(scheduled_at)) in seen:
                continue
            row = MedicationAdministration(
                admission_id=admission.id,
                patient_id=admission.patient_id,
                medication_id=med.id,
                drug_name=med.name,
                dose=med.dose,
                route="oral",
                scheduled_at=scheduled_at,
                status=MARStatus.due,
            )
            db.add(row)
            created.append(row)
    if created:
        await db.flush()
    return sorted(existing + created, key=lambda a: _naive_utc(a.scheduled_at))


def _admin_dict(
    a: MedicationAdministration, *, patient_name: str = "", bed: str = "", ward: str = ""
) -> dict[str, Any]:
    overdue = a.status == MARStatus.due and _naive_utc(a.scheduled_at) < _naive_utc(_now())
    return {
        "id": str(a.id),
        "admission_id": str(a.admission_id),
        "patient_id": str(a.patient_id),
        "patient_name": patient_name,
        "bed": bed,
        "ward": ward,
        "drug_name": a.drug_name,
        "dose": a.dose,
        "route": a.route,
        "scheduled_at": a.scheduled_at.isoformat(),
        "status": a.status.value,
        "overdue": overdue,
        "administered_at": a.administered_at.isoformat() if a.administered_at else None,
        "reason": a.reason,
        "notes": a.notes,
    }


async def _admission_context(db: AsyncSession, adm: Admission) -> tuple[str, str, str]:
    patient = await db.get(Patient, adm.patient_id)
    bed = await db.get(Bed, adm.bed_id) if adm.bed_id else None
    ward = await db.get(Ward, bed.ward_id) if bed else None
    return (
        patient.full_name if patient else "Unknown",
        bed.bed_number if bed else "—",
        ward.name_en if ward else "—",
    )


async def get_admission_mar(
    db: AsyncSession, admission_id: UUID, *, on_day: date_cls | None = None
) -> dict[str, Any]:
    """Full MAR for one admission on a day (generating the schedule if needed)."""
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    on_day = on_day or date_cls.today()
    rows = await ensure_schedule(db, adm, on_day)
    name, bed, ward = await _admission_context(db, adm)
    return {
        "admission_id": str(adm.id),
        "patient_name": name,
        "bed": bed,
        "ward": ward,
        "date": on_day.isoformat(),
        "administrations": [_admin_dict(a, patient_name=name, bed=bed, ward=ward) for a in rows],
    }


async def list_due(
    db: AsyncSession,
    *,
    hospital_id: UUID | None = None,
    on_day: date_cls | None = None,
) -> list[dict[str, Any]]:
    """Ward-wide 'meds due' list — the med-round view.

    Ensures today's schedule for every admitted patient, then returns the
    still-due (and overdue) doses ordered by scheduled time.
    """
    on_day = on_day or date_cls.today()
    stmt = select(Admission).where(Admission.status == AdmissionStatus.admitted)
    if hospital_id is not None:
        stmt = stmt.where(Admission.hospital_id == hospital_id)
    admissions = (await db.execute(stmt)).scalars().all()

    due: list[dict[str, Any]] = []
    for adm in admissions:
        rows = await ensure_schedule(db, adm, on_day)
        if not any(a.status == MARStatus.due for a in rows):
            continue
        name, bed, ward = await _admission_context(db, adm)
        for a in rows:
            if a.status == MARStatus.due:
                due.append(_admin_dict(a, patient_name=name, bed=bed, ward=ward))
    return sorted(due, key=lambda d: d["scheduled_at"])


async def record_administration(
    db: AsyncSession,
    administration_id: UUID,
    *,
    action: str,
    route: str | None = None,
    reason: str | None = None,
    notes: str | None = None,
    actor: UUID | None = None,
) -> dict[str, Any]:
    """Sign off a dose: ``given`` | ``held`` | ``missed``.

    ``held`` and ``missed`` require a ``reason`` (safety + audit). Only a
    still-``due`` dose can be acted on.

    Raises:
        LookupError: Administration row not found.
        ValueError: Bad action, already actioned, or missing reason.
    """
    a = await db.get(MedicationAdministration, administration_id)
    if a is None:
        raise LookupError("Administration not found")
    if a.status != MARStatus.due:
        raise ValueError("This dose has already been recorded")
    try:
        target = MARStatus(action)
    except ValueError as exc:
        raise ValueError(f"Invalid action: {action}") from exc
    if target == MARStatus.due:
        raise ValueError("Invalid action: due")
    if target in (MARStatus.held, MARStatus.missed) and not (reason and reason.strip()):
        raise ValueError(f"A reason is required to mark a dose {target.value}")

    a.status = target
    a.administered_at = _now()
    a.given_by = actor
    if route:
        a.route = route
    a.reason = reason.strip() if reason else None
    a.notes = notes
    await db.flush()
    return _admin_dict(a)

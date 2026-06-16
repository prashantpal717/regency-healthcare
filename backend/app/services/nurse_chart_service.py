"""Nursing chart service — care plans, intake/output, escalations (Phase 4).

Rounds out bedside care on top of the IPD foundation:

- **Care plan** — a goal/intervention checklist per admission (open → met).
- **Intake/Output** — fluid measurements with a running balance (intake − output).
- **Escalation** — a nurse raises a flag to the attending doctor; severity is
  auto-graded from the latest vitals via a server-side NEWS2-style score.

Design (``services/CLAUDE.md``): vendor-agnostic; domain errors as ``ValueError``
(→400) / ``LookupError`` (→404); audited via ``AuditMiddleware``.
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import Admission, AdmissionStatus, Bed, Ward
from app.models.nursing import (
    CarePlanCategory,
    CarePlanItem,
    CarePlanStatus,
    ClinicalEscalation,
    EscalationSeverity,
    EscalationStatus,
    IntakeOutputEvent,
    IOKind,
)
from app.models.patient import Patient, Vital


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _enum(value: str, enum_cls: Any, field: str) -> Any:
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value}") from exc


async def _require_admission(db: AsyncSession, admission_id: UUID) -> Admission:
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    return adm


# ── Care plan ────────────────────────────────────────────────────────────────

def _care_item_dict(i: CarePlanItem) -> dict[str, Any]:
    return {
        "id": str(i.id),
        "admission_id": str(i.admission_id),
        "category": i.category.value,
        "description": i.description,
        "status": i.status.value,
        "met_at": i.met_at.isoformat() if i.met_at else None,
        "created_at": i.created_at.isoformat() if i.created_at else None,
    }


async def list_care_plan(db: AsyncSession, admission_id: UUID) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(CarePlanItem)
            .where(CarePlanItem.admission_id == admission_id)
            .order_by(CarePlanItem.created_at.asc())
        )
    ).scalars().all()
    return [_care_item_dict(i) for i in rows]


async def add_care_plan_item(
    db: AsyncSession,
    admission_id: UUID,
    *,
    description: str,
    category: str = "intervention",
    created_by: UUID | None = None,
) -> dict[str, Any]:
    adm = await _require_admission(db, admission_id)
    if not description.strip():
        raise ValueError("Care plan item needs a description")
    item = CarePlanItem(
        admission_id=adm.id,
        patient_id=adm.patient_id,
        category=_enum(category, CarePlanCategory, "category"),
        description=description.strip(),
        status=CarePlanStatus.open,
        created_by=created_by,
    )
    db.add(item)
    await db.flush()
    return _care_item_dict(item)


async def update_care_plan_item(db: AsyncSession, item_id: UUID, status: str) -> dict[str, Any]:
    item = await db.get(CarePlanItem, item_id)
    if item is None:
        raise LookupError("Care plan item not found")
    target = _enum(status, CarePlanStatus, "status")
    item.status = target
    item.met_at = _now() if target == CarePlanStatus.met else None
    await db.flush()
    return _care_item_dict(item)


# ── Intake / Output ──────────────────────────────────────────────────────────

def _io_dict(e: IntakeOutputEvent) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "admission_id": str(e.admission_id),
        "kind": e.kind.value,
        "event_type": e.event_type,
        "volume_ml": e.volume_ml,
        "recorded_at": e.recorded_at.isoformat(),
        "notes": e.notes,
    }


async def record_io(
    db: AsyncSession,
    admission_id: UUID,
    *,
    kind: str,
    event_type: str,
    volume_ml: int,
    notes: str | None = None,
    recorded_by: UUID | None = None,
) -> dict[str, Any]:
    adm = await _require_admission(db, admission_id)
    if volume_ml <= 0:
        raise ValueError("Volume must be a positive number of millilitres")
    event = IntakeOutputEvent(
        admission_id=adm.id,
        patient_id=adm.patient_id,
        kind=_enum(kind, IOKind, "kind"),
        event_type=event_type.strip() or "other",
        volume_ml=volume_ml,
        recorded_at=_now(),
        recorded_by=recorded_by,
        notes=notes,
    )
    db.add(event)
    await db.flush()
    return _io_dict(event)


async def io_summary(
    db: AsyncSession, admission_id: UUID, *, on_day: date_cls | None = None
) -> dict[str, Any]:
    """Today's I/O events plus the running balance (intake − output, ml)."""
    await _require_admission(db, admission_id)
    on_day = on_day or date_cls.today()
    events = (
        await db.execute(
            select(IntakeOutputEvent)
            .where(IntakeOutputEvent.admission_id == admission_id)
            .order_by(IntakeOutputEvent.recorded_at.desc())
        )
    ).scalars().all()
    # Filter to the requested day in Python (SQLite stores tz-aware as naive).
    todays = [e for e in events if e.recorded_at.date() == on_day]
    intake = sum(e.volume_ml for e in todays if e.kind == IOKind.intake)
    output = sum(e.volume_ml for e in todays if e.kind == IOKind.output)
    return {
        "admission_id": str(admission_id),
        "date": on_day.isoformat(),
        "intake_ml": intake,
        "output_ml": output,
        "balance_ml": intake - output,
        "events": [_io_dict(e) for e in todays],
    }


# ── Escalation ───────────────────────────────────────────────────────────────

def _news2_severity(v: Vital | None) -> tuple[EscalationSeverity, str]:
    """Grade the latest vitals into an escalation severity + a short summary.

    A coarse NEWS2-style aggregate (SpO₂, heart rate, systolic BP, temperature) —
    a triage cue, not a clinical-grade score.
    """
    if v is None:
        return EscalationSeverity.medium, "No recent vitals on record"
    score = 0
    if v.spo2 is not None:
        score += 3 if v.spo2 < 92 else 2 if v.spo2 <= 93 else 1 if v.spo2 <= 95 else 0
    if v.heart_rate is not None:
        hr = v.heart_rate
        score += (
            3 if hr <= 40 else 1 if hr <= 50 else 0 if hr <= 90
            else 1 if hr <= 110 else 2 if hr <= 130 else 3
        )
    if v.bp_systolic is not None:
        s = v.bp_systolic
        score += 3 if s <= 90 else 2 if s <= 100 else 1 if s <= 110 else 3 if s >= 220 else 0
    if v.temperature_c is not None:
        c = float(v.temperature_c)
        score += 3 if c < 35 else 1 if c <= 36 else 0 if c <= 38 else 1 if c <= 39 else 2
    severity = (
        EscalationSeverity.critical if score >= 7
        else EscalationSeverity.high if score >= 5
        else EscalationSeverity.medium if score >= 1
        else EscalationSeverity.low
    )
    parts = []
    if v.bp_systolic is not None and v.bp_diastolic is not None:
        parts.append(f"BP {v.bp_systolic}/{v.bp_diastolic}")
    if v.heart_rate is not None:
        parts.append(f"HR {v.heart_rate}")
    if v.spo2 is not None:
        parts.append(f"SpO₂ {v.spo2}%")
    summary = (", ".join(parts) + f" (NEWS2≈{score})") if parts else f"NEWS2≈{score}"
    return severity, summary


def _escalation_dict(
    e: ClinicalEscalation, *, patient_name: str = "", bed: str = "", ward: str = ""
) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "admission_id": str(e.admission_id),
        "patient_id": str(e.patient_id),
        "patient_name": patient_name,
        "bed": bed,
        "ward": ward,
        "severity": e.severity.value,
        "reason": e.reason,
        "vitals_summary": e.vitals_summary,
        "status": e.status.value,
        "acknowledged_at": e.acknowledged_at.isoformat() if e.acknowledged_at else None,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


async def _ctx(db: AsyncSession, adm: Admission) -> tuple[str, str, str]:
    patient = await db.get(Patient, adm.patient_id)
    bed = await db.get(Bed, adm.bed_id) if adm.bed_id else None
    ward = await db.get(Ward, bed.ward_id) if bed else None
    return (
        patient.full_name if patient else "Unknown",
        bed.bed_number if bed else "—",
        ward.name_en if ward else "—",
    )


async def raise_escalation(
    db: AsyncSession,
    admission_id: UUID,
    *,
    reason: str,
    severity: str | None = None,
    raised_by: UUID | None = None,
) -> dict[str, Any]:
    """Raise an escalation to the attending. Severity auto-grades from the
    latest vitals when not supplied; the breaching vitals are snapshotted."""
    adm = await _require_admission(db, admission_id)
    if adm.status != AdmissionStatus.admitted:
        raise ValueError("Cannot escalate a non-admitted patient")
    if not reason.strip():
        raise ValueError("An escalation needs a reason")

    latest = (
        await db.execute(
            select(Vital).where(Vital.patient_id == adm.patient_id)
            .order_by(Vital.recorded_at.desc()).limit(1)
        )
    ).scalars().first()
    auto_sev, summary = _news2_severity(latest)
    sev = _enum(severity, EscalationSeverity, "severity") if severity else auto_sev

    e = ClinicalEscalation(
        admission_id=adm.id,
        patient_id=adm.patient_id,
        attending_doctor_id=adm.attending_doctor_id,
        severity=sev,
        reason=reason.strip(),
        vitals_summary=summary,
        status=EscalationStatus.open,
        raised_by=raised_by,
    )
    db.add(e)
    await db.flush()
    name, bed, ward = await _ctx(db, adm)
    return _escalation_dict(e, patient_name=name, bed=bed, ward=ward)


async def list_escalations(
    db: AsyncSession,
    *,
    hospital_id: UUID | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(ClinicalEscalation, Admission).join(
        Admission, ClinicalEscalation.admission_id == Admission.id
    )
    if status is not None:
        stmt = stmt.where(ClinicalEscalation.status == status)
    if hospital_id is not None:
        stmt = stmt.where(Admission.hospital_id == hospital_id)
    rows = (await db.execute(stmt.order_by(ClinicalEscalation.created_at.desc()))).all()
    out: list[dict[str, Any]] = []
    for e, adm in rows:
        name, bed, ward = await _ctx(db, adm)
        out.append(_escalation_dict(e, patient_name=name, bed=bed, ward=ward))
    return out


async def acknowledge_escalation(
    db: AsyncSession, escalation_id: UUID, *, actor: UUID | None = None
) -> dict[str, Any]:
    e = await db.get(ClinicalEscalation, escalation_id)
    if e is None:
        raise LookupError("Escalation not found")
    if e.status != EscalationStatus.open:
        raise ValueError("Only an open escalation can be acknowledged")
    e.status = EscalationStatus.acknowledged
    e.acknowledged_by = actor
    e.acknowledged_at = _now()
    await db.flush()
    return _escalation_dict(e)

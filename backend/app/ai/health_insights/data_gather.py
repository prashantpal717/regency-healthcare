"""Single-source data gather for the health-insights pipeline.

The graph is sync-only by design (LangGraph compiled graphs are sync),
so we collect all required patient data in ONE async function called
*before* `graph.invoke()` and inject the result into the initial state.

What we collect (all bounded — never unbounded scans):
  • Profile         — name, age, gender, blood group, conditions, allergies
  • Latest vitals   — most recent reading + a 90-day weekly-binned trend
  • Active meds     — up to 10
  • Lab findings    — last 6 lab reports, plus all "high"/"low"/"critical"
                      result items from the last 90 days
  • Recent diagnoses — last 5 from the encounters table
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment
from app.models.encounter import Diagnosis, Encounter
from app.models.lab_report import LabReport, LabResultItem, LabResultStatus
from app.models.medication import Medication, MedicationStatus
from app.models.patient import Patient, Vital


def _age_from_dob(dob: date | None) -> int | None:
    """Whole-year age — None when DOB is missing."""
    if not dob:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


async def gather_patient_snapshot(patient_id: UUID, db: AsyncSession) -> dict[str, Any]:
    """Return the full snapshot used by the LLM.

    All slices are bounded (top 5-10 rows + last-90-day filters) so the
    OpenAI prompt never blows past its token budget on a power-user
    patient with hundreds of vitals.
    """
    # ── Profile ──────────────────────────────────────────────────────
    patient = (
        await db.execute(select(Patient).where(Patient.id == patient_id))
    ).scalar_one_or_none()
    if patient is None:
        return {"error": f"patient {patient_id} not found"}

    profile = {
        "name":          patient.full_name,
        "age":           _age_from_dob(patient.date_of_birth),
        "gender":        patient.gender.value if patient.gender else None,
        "blood_group":   patient.blood_group,
        "conditions":    list(patient.conditions or []),
        "allergies":     list(patient.allergies or []),
        "previous_score": patient.ai_health_score,
    }

    # ── Vitals (latest + last-90-day trend) ──────────────────────────
    ninety_days_ago = datetime.now(timezone.utc) - timedelta(days=90)
    vitals_rows = (
        await db.execute(
            select(Vital)
            .where(Vital.patient_id == patient_id)
            .where(Vital.recorded_at >= ninety_days_ago)
            .order_by(desc(Vital.recorded_at))
            .limit(20)
        )
    ).scalars().all()

    latest_vital = None
    vitals_trend: list[dict[str, Any]] = []
    if vitals_rows:
        v = vitals_rows[0]
        latest_vital = {
            "recorded_at": v.recorded_at.isoformat(),
            "bp": f"{v.bp_systolic}/{v.bp_diastolic}" if v.bp_systolic and v.bp_diastolic else None,
            "blood_sugar": v.blood_sugar,
            "heart_rate":  v.heart_rate,
            "spo2":        v.spo2,
            "weight_kg":   float(v.weight_kg) if v.weight_kg else None,
        }
        # Compact 5-row trend — earliest, recent quartiles, latest.
        if len(vitals_rows) > 1:
            step = max(1, len(vitals_rows) // 5)
            picked = vitals_rows[::step][:5]
            for vr in reversed(picked):  # oldest → newest reads naturally
                vitals_trend.append({
                    "date":         vr.recorded_at.date().isoformat(),
                    "bp":           f"{vr.bp_systolic}/{vr.bp_diastolic}" if vr.bp_systolic and vr.bp_diastolic else None,
                    "blood_sugar":  vr.blood_sugar,
                })

    # ── Active medications ───────────────────────────────────────────
    med_rows = (
        await db.execute(
            select(Medication)
            .where(Medication.patient_id == patient_id)
            .where(Medication.status == MedicationStatus.active)
            .order_by(desc(Medication.prescribed_at))
            .limit(10)
        )
    ).scalars().all()
    medications = [
        {
            "name":      m.name,
            "dose":      m.dose,
            "frequency": m.frequency,
            "refill_due": bool(m.refill_due),
        }
        for m in med_rows
    ]

    # ── Lab findings — flagged values from recent reports ───────────
    flagged_status = (LabResultStatus.high, LabResultStatus.low, LabResultStatus.critical)
    lab_rows = (
        await db.execute(
            select(LabResultItem, LabReport)
            .join(LabReport, LabResultItem.lab_report_id == LabReport.id)
            .where(LabReport.patient_id == patient_id)
            .where(LabReport.report_date >= ninety_days_ago.date())
            .where(LabResultItem.status.in_(flagged_status))
            .order_by(desc(LabReport.report_date))
            .limit(12)
        )
    ).all()
    lab_findings = [
        {
            "test":  item.test_name_en,
            "value": item.value,
            "unit":  item.unit,
            "ref":   f"{item.reference_min}-{item.reference_max}" if item.reference_min is not None and item.reference_max is not None else None,
            "flag":  item.status.value,
            "date":  report.report_date.isoformat(),
            "panel": report.panel_name,
        }
        for item, report in lab_rows
    ]

    # ── Recent diagnoses ────────────────────────────────────────────
    dx_rows = (
        await db.execute(
            select(Diagnosis, Encounter)
            .join(Encounter, Diagnosis.encounter_id == Encounter.id)
            .where(Encounter.patient_id == patient_id)
            .order_by(desc(Encounter.started_at))
            .limit(5)
        )
    ).all()
    diagnoses = [
        {
            "icd10":       dx.icd10_code,
            "description": dx.description_en,
            "is_primary":  bool(dx.is_primary),
            "date":        enc.started_at.date().isoformat(),
        }
        for dx, enc in dx_rows
    ]

    return {
        "patient":          profile,
        "latest_vitals":    latest_vital,
        "vitals_trend":     vitals_trend,
        "medications":      medications,
        "lab_findings":     lab_findings,
        "recent_diagnoses": diagnoses,
    }

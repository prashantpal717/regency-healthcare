"""Patient data service — core business logic for the patient portal.

Pure data-access and transformation layer.  Every function takes a
``patient_id`` (UUID) and an ``AsyncSession``, queries the ORM, and
returns plain dicts that the router maps into Pydantic response models.

Key operations:

- ``get_dashboard()`` — composite payload: profile, latest vitals,
  upcoming appointments, active medications, and AI-generated risk
  scores.
- ``get_vitals_history()`` — ordered vital records with latest
  highlighted.
- ``get_appointments()`` / ``get_medications()`` — paginated lists with
  optional status filters.
- ``get_records()`` / ``get_reports()`` — clinical records and lab
  reports.
- ``update_profile()`` — partial-update demographics.
- Risk scoring is a simple heuristic, not a clinical model.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.medication import Medication, MedicationStatus
from app.models.patient import Patient, Vital
from app.models.record import HealthRecord
from app.models.report import Report
from app.models.specialty import Specialty

log = structlog.get_logger()


async def get_patient(patient_id: UUID, db: AsyncSession) -> Patient | None:
    return (
        await db.execute(select(Patient).where(Patient.id == patient_id))
    ).scalar_one_or_none()


async def get_patient_by_user_id(user_id: UUID, db: AsyncSession) -> Patient | None:
    return (
        await db.execute(select(Patient).where(Patient.user_id == user_id))
    ).scalar_one_or_none()


async def get_dashboard(patient_id: UUID, db: AsyncSession) -> dict[str, Any] | None:
    patient = await get_patient(patient_id, db)
    if not patient:
        return None

    # Latest vitals
    latest_vitals = (
        await db.execute(
            select(Vital)
            .where(Vital.patient_id == patient_id)
            .order_by(Vital.recorded_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    # Upcoming confirmed appointments
    today = date.today()
    appt_rows = (
        await db.execute(
            select(Appointment, Doctor, Specialty, Hospital)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .join(Hospital, Appointment.hospital_id == Hospital.id)
            .where(
                Appointment.patient_id == patient_id,
                Appointment.status == AppointmentStatus.confirmed,
                Appointment.appointment_date >= today,
            )
            .order_by(Appointment.appointment_date, Appointment.appointment_time)
            .limit(5)
        )
    ).all()

    upcoming = [
        {
            "id": r.Appointment.id,
            "doctor_id": r.Appointment.doctor_id,
            "doctor_name": r.Doctor.full_name,
            "specialty_name_en": r.Specialty.name_en,
            "hospital_name_en": r.Hospital.name_en,
            "type": r.Appointment.type.value,
            "status": r.Appointment.status.value,
            "appointment_date": r.Appointment.appointment_date,
            "appointment_time": r.Appointment.appointment_time,
            "chief_complaint": r.Appointment.chief_complaint,
        }
        for r in appt_rows
    ]

    # Active medications
    med_rows = (
        await db.execute(
            select(Medication, Doctor)
            .outerjoin(Doctor, Medication.prescribed_by == Doctor.id)
            .where(
                Medication.patient_id == patient_id,
                Medication.status == MedicationStatus.active,
            )
            .limit(10)
        )
    ).all()

    medications = [
        {
            "id": r.Medication.id,
            "name": r.Medication.name,
            "generic_name": r.Medication.generic_name,
            "dose": r.Medication.dose,
            "frequency": r.Medication.frequency,
            "with_food": r.Medication.with_food,
            "status": r.Medication.status.value,
            "refill_due": r.Medication.refill_due,
            "prescribed_at": r.Medication.prescribed_at,
            "valid_until": r.Medication.valid_until,
            "prescribed_by_name": r.Doctor.full_name if r.Doctor else "",
        }
        for r in med_rows
    ]

    return {
        "patient": patient,
        "latest_vitals": latest_vitals,
        "upcoming_appointments": upcoming,
        "active_medications": medications,
        "risk_scores": _risk_scores(patient, latest_vitals),
    }


async def get_vitals_history(patient_id: UUID, db: AsyncSession) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(Vital)
            .where(Vital.patient_id == patient_id)
            .order_by(Vital.recorded_at.desc())
            .limit(30)
        )
    ).scalars().all()

    return {"latest": rows[0] if rows else None, "history": list(rows)}


async def get_appointments(
    patient_id: UUID,
    db: AsyncSession,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    q = (
        select(Appointment, Doctor, Specialty, Hospital)
        .join(Doctor, Appointment.doctor_id == Doctor.id)
        .join(Specialty, Doctor.specialty_id == Specialty.id)
        .join(Hospital, Appointment.hospital_id == Hospital.id)
        .where(Appointment.patient_id == patient_id)
    )
    if status:
        q = q.where(Appointment.status == status)
    q = q.order_by(Appointment.appointment_date.desc()).offset((page - 1) * size).limit(size)

    rows = (await db.execute(q)).all()
    return [
        {
            "id": r.Appointment.id,
            "doctor_id": r.Appointment.doctor_id,
            "doctor_name": r.Doctor.full_name,
            "specialty_name_en": r.Specialty.name_en,
            "hospital_name_en": r.Hospital.name_en,
            "type": r.Appointment.type.value,
            "status": r.Appointment.status.value,
            "appointment_date": r.Appointment.appointment_date,
            "appointment_time": r.Appointment.appointment_time,
            "chief_complaint": r.Appointment.chief_complaint,
        }
        for r in rows
    ]


async def get_medications(
    patient_id: UUID, db: AsyncSession, status: str | None = None
) -> list[dict[str, Any]]:
    q = (
        select(Medication, Doctor)
        .outerjoin(Doctor, Medication.prescribed_by == Doctor.id)
        .where(Medication.patient_id == patient_id)
    )
    if status:
        q = q.where(Medication.status == status)
    rows = (await db.execute(q)).all()
    return [
        {
            "id": r.Medication.id,
            "name": r.Medication.name,
            "generic_name": r.Medication.generic_name,
            "dose": r.Medication.dose,
            "frequency": r.Medication.frequency,
            "with_food": r.Medication.with_food,
            "status": r.Medication.status.value,
            "refill_due": r.Medication.refill_due,
            "prescribed_at": r.Medication.prescribed_at,
            "valid_until": r.Medication.valid_until,
            "prescribed_by_name": r.Doctor.full_name if r.Doctor else "",
        }
        for r in rows
    ]


async def get_records(patient_id: UUID, db: AsyncSession) -> list[HealthRecord]:
    return list(
        (
            await db.execute(
                select(HealthRecord)
                .where(HealthRecord.patient_id == patient_id)
                .order_by(HealthRecord.recorded_date.desc())
            )
        ).scalars().all()
    )


async def get_reports(patient_id: UUID, db: AsyncSession) -> list[Report]:
    return list(
        (
            await db.execute(
                select(Report)
                .where(Report.patient_id == patient_id)
                .order_by(Report.report_date.desc())
            )
        ).scalars().all()
    )


async def update_profile(
    patient_id: UUID, data: dict[str, Any], db: AsyncSession
) -> Patient | None:
    patient = await get_patient(patient_id, db)
    if not patient:
        return None

    # Gender comes off the wire as a free-form string ("Male", "female", …).
    # Coerce to the canonical Gender enum so the column constraint holds.
    if "gender" in data and isinstance(data["gender"], str):
        from app.models.patient import Gender
        try:
            data["gender"] = Gender(data["gender"].lower())
        except ValueError:
            data.pop("gender")  # drop invalid value rather than 500

    # Strip empty strings on the trimmable text fields so the UI's "clear and
    # save" gesture actually nulls the column.
    for key in (
        "full_name", "blood_group",
        # Address text fields — same trim-and-null behaviour so a patient
        # who clears their landmark actually sees it disappear.
        "address_line1", "address_line2", "landmark", "city", "district",
        "state", "country", "pincode",
    ):
        if key in data and isinstance(data[key], str):
            data[key] = data[key].strip() or None
            if data[key] is None and key == "full_name":
                # full_name is NOT NULL — refuse to blank it
                data.pop(key)

    # Stamp consent timestamps when the flag flips. We never let a patient
    # *withdraw* data_processing consent via this endpoint (DPDP allows
    # withdrawal, but doing so should trigger a separate account-deletion
    # flow rather than silently leave a half-orphaned profile).
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    if "consent_marketing" in data:
        data["consent_marketing_at"] = now if data["consent_marketing"] else None
    if "consent_abdm_sharing" in data:
        data["consent_abdm_sharing_at"] = now if data["consent_abdm_sharing"] else None

    # ``emergency_contact`` arrives as a validated ``EmergencyContact`` model
    # dumped to a dict by the router (``model_dump(exclude_none=True)``) —
    # its optional ``date_of_birth`` is a Python ``date``, which the JSON
    # column can't serialize directly. Stringify before persisting.
    ec = data.get("emergency_contact")
    if isinstance(ec, dict) and ec.get("date_of_birth") is not None:
        dob = ec["date_of_birth"]
        ec["date_of_birth"] = dob.isoformat() if hasattr(dob, "isoformat") else dob

    for key, val in data.items():
        if val is not None or key in (
            "consent_marketing", "consent_abdm_sharing",
            "consent_marketing_at", "consent_abdm_sharing_at",
        ):
            setattr(patient, key, val)
    await db.commit()
    await db.refresh(patient)
    return patient


def _risk_scores(patient: Patient, vitals: Vital | None) -> list[dict[str, Any]]:
    conditions = [str(c).lower() for c in (patient.conditions or [])]
    scores = []

    diabetes = 20
    if any("diabet" in c or "sugar" in c for c in conditions):
        diabetes = 60
    if vitals and vitals.blood_sugar and vitals.blood_sugar > 126:
        diabetes = min(diabetes + 30, 100)
    scores.append({"label": "Diabetes Risk", "value": diabetes, "max_value": 100, "level": _level(diabetes)})

    cardiac = 15
    if any("hypertension" in c or "cardiac" in c or "heart" in c for c in conditions):
        cardiac = 50
    if vitals and vitals.bp_systolic and vitals.bp_systolic > 140:
        cardiac = min(cardiac + 25, 100)
    scores.append({"label": "Cardiac Risk", "value": cardiac, "max_value": 100, "level": _level(cardiac)})

    return scores


def _level(v: int) -> str:
    return "low" if v < 30 else ("moderate" if v < 60 else "high")

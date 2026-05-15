"""Doctor co-pilot service — AI-assisted clinical workflows.

Implements the two streaming endpoints and the SOAP approval flow:

- ``brief_and_differentials_stream()`` — builds a patient context
  (demographics, vitals, medications), streams a free-text brief via
  the LLM, then appends a structured differentials JSON event.
- ``soap_stream()`` — takes consultation notes, streams an LLM-generated
  SOAP note, and persists the draft in the ``soap_notes`` table.
- ``approve_soap()`` / ``reject_soap()`` — HITL status transitions on
  a previously generated SOAP draft.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

import structlog
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.ai.prompts import COPILOT_DIFFERENTIALS_SYSTEM, COPILOT_SOAP_SYSTEM
from app.models.appointment import Appointment
from app.models.medication import Medication, MedicationStatus
from app.models.patient import Patient, Vital
from app.models.soap_note import GeneratedBy, SOAPNote, SOAPStatus

log = structlog.get_logger()


async def _build_patient_brief(patient_id: UUID, chief_complaint: str, db: AsyncSession) -> dict[str, Any]:
    patient = (
        await db.execute(select(Patient).where(Patient.id == patient_id))
    ).scalar_one_or_none()
    if not patient:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")

    vitals = (
        await db.execute(
            select(Vital)
            .where(Vital.patient_id == patient_id)
            .order_by(Vital.recorded_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    meds = list(
        (
            await db.execute(
                select(Medication).where(
                    Medication.patient_id == patient_id,
                    Medication.status == MedicationStatus.active,
                )
            )
        ).scalars().all()
    )

    # Calculate age
    age: int | None = None
    if patient.date_of_birth:
        today = date.today()
        dob = patient.date_of_birth
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    # Count prior appointments (as specialty visits proxy)
    prior_visits = (
        await db.execute(
            select(Appointment).where(Appointment.patient_id == patient_id)
        )
    ).scalars()
    prior_count = len(list(prior_visits))

    return {
        "patient_id": patient_id,
        "full_name": patient.full_name,
        "age": age,
        "gender": patient.gender.value if patient.gender else None,
        "conditions": [str(c) for c in (patient.conditions or [])],
        "allergies": [str(a) for a in (patient.allergies or [])],
        "current_medications": [m.name for m in meds],
        "latest_vitals": vitals,
        "prior_specialty_visits": prior_count,
        "chief_complaint": chief_complaint,
    }


async def brief_and_differentials_stream(
    patient_id: UUID,
    chief_complaint: str,
    db: AsyncSession,
) -> AsyncIterator[str]:
    brief = await _build_patient_brief(patient_id, chief_complaint, db)

    # Yield patient brief as first event
    brief_payload = {
        "type": "brief",
        "data": {
            "patient_id": str(brief["patient_id"]),
            "full_name": brief["full_name"],
            "age": brief["age"],
            "gender": brief["gender"],
            "conditions": brief["conditions"],
            "allergies": brief["allergies"],
            "current_medications": brief["current_medications"],
            "prior_specialty_visits": brief["prior_specialty_visits"],
        },
    }
    yield f"data: {json.dumps(brief_payload)}\n\n"

    # Build LLM prompt for differentials
    vitals = brief["latest_vitals"]
    vitals_str = ""
    if vitals:
        parts = []
        if vitals.bp_systolic:
            parts.append(f"BP {vitals.bp_systolic}/{vitals.bp_diastolic} mmHg")
        if vitals.blood_sugar:
            parts.append(f"Blood Sugar {vitals.blood_sugar} mg/dL")
        if vitals.heart_rate:
            parts.append(f"HR {vitals.heart_rate} bpm")
        if vitals.spo2:
            parts.append(f"SpO2 {vitals.spo2}%")
        vitals_str = ", ".join(parts)

    prompt = (
        f"Patient: {brief['full_name']}, {brief['age'] or 'unknown'} y/o {brief['gender'] or ''}\n"
        f"Chief Complaint: {chief_complaint}\n"
        f"Known Conditions: {', '.join(brief['conditions']) or 'none'}\n"
        f"Allergies: {', '.join(brief['allergies']) or 'none'}\n"
        f"Current Medications: {', '.join(brief['current_medications']) or 'none'}\n"
        f"Latest Vitals: {vitals_str or 'not available'}\n"
    )

    llm = get_llm_client()
    full_response = await llm.complete(
        system=COPILOT_DIFFERENTIALS_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=1024,
        temperature=0.3,
        intent="differentials",
    )

    try:
        parsed = json.loads(full_response)
        differentials = parsed.get("differentials", [])
    except (json.JSONDecodeError, AttributeError):
        differentials = []

    for i, diff in enumerate(differentials):
        yield f"data: {json.dumps({'type': 'differential', 'index': i, 'data': diff})}\n\n"

    yield "data: {\"type\": \"done\"}\n\n"


async def soap_stream(
    appointment_id: UUID,
    consultation_notes: str,
    db: AsyncSession,
) -> AsyncIterator[str]:
    appt = (
        await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    ).scalar_one_or_none()
    if not appt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appointment not found")

    llm = get_llm_client()
    full_response = await llm.complete(
        system=COPILOT_SOAP_SYSTEM,
        messages=[{"role": "user", "content": consultation_notes}],
        max_tokens=2048,
        temperature=0.2,
        intent="soap",
    )

    try:
        parsed = json.loads(full_response)
    except (json.JSONDecodeError, AttributeError):
        parsed = {
            "subjective": consultation_notes,
            "objective": "[needs clarification]",
            "assessment": "[needs clarification]",
            "plan": "[needs clarification]",
        }

    # Persist the draft note
    note = SOAPNote(
        appointment_id=appointment_id,
        generated_by=GeneratedBy.ai,
        subjective=parsed.get("subjective"),
        objective=parsed.get("objective"),
        assessment=parsed.get("assessment"),
        plan=parsed.get("plan"),
        status=SOAPStatus.pending_review,
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)

    for key in ("subjective", "objective", "assessment", "plan"):
        yield f"data: {json.dumps({'type': 'section', 'key': key, 'content': parsed.get(key, '')})}\n\n"

    yield f"data: {json.dumps({'type': 'done', 'note_id': str(note.id)})}\n\n"


async def approve_soap(
    note_id: UUID, doctor_notes: str | None, db: AsyncSession
) -> SOAPNote:
    note = (
        await db.execute(select(SOAPNote).where(SOAPNote.id == note_id))
    ).scalar_one_or_none()
    if not note:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "SOAP note not found")

    note.status = SOAPStatus.approved
    note.doctor_notes = doctor_notes
    note.approved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(note)
    return note


async def reject_soap(note_id: UUID, reason: str, db: AsyncSession) -> SOAPNote:
    note = (
        await db.execute(select(SOAPNote).where(SOAPNote.id == note_id))
    ).scalar_one_or_none()
    if not note:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "SOAP note not found")

    note.status = SOAPStatus.rejected
    note.doctor_notes = reason
    await db.commit()
    await db.refresh(note)
    return note

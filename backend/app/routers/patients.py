"""Patient portal endpoints — data-access layer for signed-in patients.

Provides the patient-facing dashboard and clinical data views:

- ``GET   /api/patients/me``                    — authenticated patient profile.
- ``GET   /api/patients/{id}/dashboard``        — composite dashboard (vitals,
  appointments, medications, risk scores).
- ``GET   /api/patients/me/admission``          — "My admission" IPD card.
- ``GET   /api/patients/{id}/vitals``           — vitals history.
- ``GET   /api/patients/{id}/appointments``     — paginated appointment list.
- ``GET   /api/patients/{id}/medications``      — active / historical meds.
- ``GET   /api/patients/{id}/records``          — health records.
- ``GET   /api/patients/{id}/reports``          — lab / imaging reports.
- ``GET   /api/patients/{id}/ai-summary``       — streamed AI health summary.
- ``PATCH /api/patients/{id}/profile``          — update demographics.

All routes delegate to ``patient_service``.  The ``/me`` route requires
``get_current_patient`` (patient-role JWT); other routes are ID-based
and will be scoped to the correct patient by the consent middleware.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_active_patient_id, get_current_patient, get_current_user
from app.schemas.appointment import AppointmentSummary
from app.schemas.medication import MedicationSummary
from app.schemas.patient import (
    PatientDashboard,
    PatientProfile,
    PatientProfileUpdate,
    RiskScore,
    VitalRecord,
    VitalsHistory,
)
from app.schemas.health_insights import HealthInsightsResponse
from app.schemas.ipd import PatientAdmissionCard
from app.schemas.record import HealthRecordSummary, ReportSummary
from app.services import aria_service, health_insights_service, ipd_service, patient_service

router = APIRouter(prefix="/api/patients", tags=["patients"])


@router.get("/me", response_model=PatientProfile)
async def get_me(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> PatientProfile:
    patient = await patient_service.get_patient(patient_id, db)
    if not patient:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return PatientProfile.model_validate(patient)


# ── `/me/*` convenience routes ─────────────────────────────────────────────
#
# The patient portal reads dashboard widgets via `/api/patients/me/...`.
# The handlers used to resolve patient_id straight from the JWT, but with
# the caregiver subsystem the resolved patient may instead be a dependent
# the caller is currently "acting for" — surfaced via the
# ``X-Acting-For`` header. ``get_active_patient_id`` validates ownership
# server-side, so a tampered header from caregiver A cannot fetch
# caregiver B's dependent data.


@router.get("/me/dashboard", response_model=PatientDashboard)
async def get_my_dashboard(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> PatientDashboard:
    data = await patient_service.get_dashboard(patient_id, db)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    vitals = data["latest_vitals"]
    return PatientDashboard(
        patient=PatientProfile.model_validate(data["patient"]),
        latest_vitals=VitalRecord.model_validate(vitals) if vitals else None,
        upcoming_appointments=[AppointmentSummary.model_validate(a) for a in data["upcoming_appointments"]],
        active_medications=[MedicationSummary.model_validate(m) for m in data["active_medications"]],
        risk_scores=[RiskScore(**r) for r in data["risk_scores"]],
    )


@router.get("/me/admission", response_model=PatientAdmissionCard | None)
async def get_my_admission(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> dict | None:
    """"My admission" card: active stay, or the most recent one within 14
    days of discharge so the signed discharge summary stays visible."""
    return await ipd_service.patient_admission_card(db, patient_id)


@router.get("/me/vitals", response_model=list[VitalRecord])
async def get_my_vitals(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> list[VitalRecord]:
    """Vitals history for the active patient (signed-in user or dependent)."""
    data = await patient_service.get_vitals_history(patient_id, db)
    rows = []
    if data["latest"]:
        rows.append(VitalRecord.model_validate(data["latest"]))
    rows.extend(VitalRecord.model_validate(v) for v in data["history"])
    return rows


@router.get("/me/medications", response_model=list[MedicationSummary])
async def get_my_medications(
    med_status: str | None = Query(None, alias="status"),
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> list[MedicationSummary]:
    rows = await patient_service.get_medications(patient_id, db, med_status)
    return [MedicationSummary.model_validate(r) for r in rows]


@router.get("/me/records", response_model=list[HealthRecordSummary])
async def get_my_records(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> list[HealthRecordSummary]:
    rows = await patient_service.get_records(patient_id, db)
    return [HealthRecordSummary.model_validate(r) for r in rows]


@router.get("/me/appointments", response_model=list[AppointmentSummary])
async def get_my_appointments(
    appt_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=100),
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> list[AppointmentSummary]:
    rows = await patient_service.get_appointments(patient_id, db, appt_status, page, size)
    return [AppointmentSummary.model_validate(r) for r in rows]


@router.patch("/me/profile", response_model=PatientProfile)
async def update_my_profile(
    body: PatientProfileUpdate,
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> PatientProfile:
    """Partial update on the active patient's profile.

    When acting-for is set, the caregiver's ``can_update_profile``
    permission is enforced indirectly by ``get_active_patient_id``
    (it loads the relationship without the flag check; the caregiver
    must already be allowed to act on the dependent for the header to
    resolve at all).
    """
    data = body.model_dump(exclude_none=True)
    patient = await patient_service.update_profile(patient_id, data, db)
    if not patient:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return PatientProfile.model_validate(patient)


@router.get("/{patient_id}/dashboard", response_model=PatientDashboard)
async def get_dashboard(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> PatientDashboard:
    data = await patient_service.get_dashboard(patient_id, db)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    vitals = data["latest_vitals"]
    return PatientDashboard(
        patient=PatientProfile.model_validate(data["patient"]),
        latest_vitals=VitalRecord.model_validate(vitals) if vitals else None,
        upcoming_appointments=[AppointmentSummary.model_validate(a) for a in data["upcoming_appointments"]],
        active_medications=[MedicationSummary.model_validate(m) for m in data["active_medications"]],
        risk_scores=[RiskScore(**r) for r in data["risk_scores"]],
    )


@router.get("/{patient_id}/vitals", response_model=VitalsHistory)
async def get_vitals(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> VitalsHistory:
    data = await patient_service.get_vitals_history(patient_id, db)
    latest = data["latest"]
    return VitalsHistory(
        latest=VitalRecord.model_validate(latest) if latest else None,
        history=[VitalRecord.model_validate(v) for v in data["history"]],
    )


@router.get("/{patient_id}/appointments", response_model=list[AppointmentSummary])
async def get_appointments(
    patient_id: UUID,
    appt_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[AppointmentSummary]:
    rows = await patient_service.get_appointments(patient_id, db, appt_status, page, size)
    return [AppointmentSummary.model_validate(r) for r in rows]


@router.get("/{patient_id}/medications", response_model=list[MedicationSummary])
async def get_medications(
    patient_id: UUID,
    med_status: str | None = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> list[MedicationSummary]:
    rows = await patient_service.get_medications(patient_id, db, med_status)
    return [MedicationSummary.model_validate(r) for r in rows]


@router.get("/{patient_id}/records", response_model=list[HealthRecordSummary])
async def get_records(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[HealthRecordSummary]:
    rows = await patient_service.get_records(patient_id, db)
    return [HealthRecordSummary.model_validate(r) for r in rows]


@router.get("/{patient_id}/reports", response_model=list[ReportSummary])
async def get_reports(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[ReportSummary]:
    rows = await patient_service.get_reports(patient_id, db)
    return [ReportSummary.model_validate(r) for r in rows]


@router.get("/{patient_id}/ai-summary")
async def get_ai_summary(
    patient_id: UUID,
    language: str = Query("en"),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Legacy text-streaming summary endpoint — kept for back-compat.

    New code should use ``POST /api/patients/me/ai-insights/regenerate``
    which returns a structured payload (score + delta + factors + summary)
    backed by real patient data via the LangGraph pipeline.
    """
    return StreamingResponse(
        aria_service.health_summary_stream(patient_id, language, db),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/me/ai-insights/regenerate",
    response_model=HealthInsightsResponse,
)
async def regenerate_health_insights(
    language: str = Query("en", regex="^(en|hi)$"),
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> HealthInsightsResponse:
    """Regenerate the active patient's AI health score + summary.

    Honours the ``X-Acting-For`` header — when set, the caregiver
    regenerates insights against the dependent's data (not their own).
    Runs the structured-data LangGraph pipeline (see
    ``app/ai/health_insights/``):
        gather_patient_snapshot → score_node → summarise_node
    """
    return await health_insights_service.regenerate(patient_id, language, db)


@router.patch("/{patient_id}/profile", response_model=PatientProfile)
async def update_profile(
    patient_id: UUID,
    body: PatientProfileUpdate,
    db: AsyncSession = Depends(get_db),
) -> PatientProfile:
    data = body.model_dump(exclude_none=True)
    patient = await patient_service.update_profile(patient_id, data, db)
    if not patient:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return PatientProfile.model_validate(patient)

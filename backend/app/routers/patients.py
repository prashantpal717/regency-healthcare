"""Patient portal endpoints — data-access layer for signed-in patients.

Provides the patient-facing dashboard and clinical data views:

- ``GET   /api/patients/me``                    — authenticated patient profile.
- ``GET   /api/patients/{id}/dashboard``        — composite dashboard (vitals,
  appointments, medications, risk scores).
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
from app.dependencies import CurrentUser, get_current_patient, get_current_user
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
from app.schemas.record import HealthRecordSummary, ReportSummary
from app.services import aria_service, health_insights_service, patient_service

router = APIRouter(prefix="/api/patients", tags=["patients"])


@router.get("/me", response_model=PatientProfile)
async def get_me(
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> PatientProfile:
    assert user.patient_id is not None
    patient = await patient_service.get_patient(user.patient_id, db)
    if not patient:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return PatientProfile.model_validate(patient)


# ── `/me/*` convenience routes ─────────────────────────────────────────────
#
# The patient portal reads dashboard widgets via `/api/patients/me/...` so it
# never has to pass its own patient_id back to the server (the JWT already
# carries it). Each handler simply resolves `patient_id` from the JWT and
# delegates to the same service used by the `/{patient_id}/...` admin paths.


@router.get("/me/dashboard", response_model=PatientDashboard)
async def get_my_dashboard(
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> PatientDashboard:
    assert user.patient_id is not None
    data = await patient_service.get_dashboard(user.patient_id, db)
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


@router.get("/me/vitals", response_model=list[VitalRecord])
async def get_my_vitals(
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> list[VitalRecord]:
    """Vitals history for the signed-in patient, newest-first."""
    assert user.patient_id is not None
    data = await patient_service.get_vitals_history(user.patient_id, db)
    rows = []
    if data["latest"]:
        rows.append(VitalRecord.model_validate(data["latest"]))
    rows.extend(VitalRecord.model_validate(v) for v in data["history"])
    return rows


@router.get("/me/medications", response_model=list[MedicationSummary])
async def get_my_medications(
    med_status: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> list[MedicationSummary]:
    assert user.patient_id is not None
    rows = await patient_service.get_medications(user.patient_id, db, med_status)
    return [MedicationSummary.model_validate(r) for r in rows]


@router.get("/me/records", response_model=list[HealthRecordSummary])
async def get_my_records(
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> list[HealthRecordSummary]:
    assert user.patient_id is not None
    rows = await patient_service.get_records(user.patient_id, db)
    return [HealthRecordSummary.model_validate(r) for r in rows]


@router.get("/me/appointments", response_model=list[AppointmentSummary])
async def get_my_appointments(
    appt_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=100),
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> list[AppointmentSummary]:
    assert user.patient_id is not None
    rows = await patient_service.get_appointments(user.patient_id, db, appt_status, page, size)
    return [AppointmentSummary.model_validate(r) for r in rows]


@router.patch("/me/profile", response_model=PatientProfile)
async def update_my_profile(
    body: PatientProfileUpdate,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> PatientProfile:
    """Partial update on the signed-in patient's own profile.

    Matches `/me/dashboard`, `/me/vitals` etc. — derives patient_id from
    the JWT so the client never has to pass it back. Empty-field-skip is
    handled by `exclude_none=True`.
    """
    assert user.patient_id is not None
    data = body.model_dump(exclude_none=True)
    patient = await patient_service.update_profile(user.patient_id, data, db)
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
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> HealthInsightsResponse:
    """Regenerate the signed-in patient's AI health score + summary.

    Runs the structured-data LangGraph pipeline (see
    ``app/ai/health_insights/``):
        gather_patient_snapshot → score_node → summarise_node

    Result is persisted on the ``patients`` row so subsequent dashboard
    loads (without re-running the LLM) still see the latest values, and
    returned to the caller for immediate UI update. Falls back to a
    deterministic rule-based score + template summary if OpenAI is
    unreachable so the dashboard never sees a null payload.
    """
    assert user.patient_id is not None
    return await health_insights_service.regenerate(user.patient_id, language, db)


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

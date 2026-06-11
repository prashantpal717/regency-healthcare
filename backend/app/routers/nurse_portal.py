"""Nurse portal endpoints — ward overview & bedside vitals (Phase 1).

    GET   /api/nurse/dashboard                          — ward board + metrics
    GET   /api/nurse/admissions/{admission_id}          — patient + vitals history
    POST  /api/nurse/admissions/{admission_id}/vitals   — record a vitals reading

Routers stay thin (``routers/CLAUDE.md`` #1): validate input, delegate to
:mod:`app.services.nurse_service`, map domain errors to HTTP (``ValueError`` →
400, ``LookupError`` → 404). Auth uses ``get_optional_user`` so audit rows carry
a ``user_id`` when a nurse token is present — matching the admin-portal
convention of pairing an open backend with a frontend ``<AdminGuard allow=
["nurse"]>``.

Patient data here is **clinical** (vitals); the recording route mutates patient
data and is captured by ``AuditMiddleware`` automatically.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_optional_user
from app.schemas.nurse import (
    AddCarePlanItemRequest,
    AdmissionMAR,
    CarePlanItemOut,
    CreateHandoverRequest,
    CreateTaskRequest,
    EscalationOut,
    HandoverDraftRequest,
    HandoverItem,
    HandoverSBAR,
    IOSummary,
    MARAdministration,
    NurseAdmissionDetail,
    NurseDashboard,
    RaiseEscalationRequest,
    RecordAdministrationRequest,
    RecordIORequest,
    RecordVitalsRequest,
    TaskItem,
    UpdateCarePlanItemRequest,
    UpdateTaskRequest,
    VitalReadingItem,
)
from app.services import (
    nurse_chart_service,
    nurse_mar_service,
    nurse_service,
    nurse_task_service,
)


def _parse_day(value: str | None):
    """Parse an ISO date (YYYY-MM-DD); raise ValueError (→400) on bad input."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).date()
    except ValueError as exc:
        raise ValueError(f"Invalid date: {value}") from exc

router = APIRouter(prefix="/api/nurse", tags=["nurse"])


def _parse_dt(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp; raise ValueError (→400) on bad input."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Invalid datetime: {value}") from exc


@router.get("/dashboard", response_model=NurseDashboard)
async def get_dashboard(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Nurse ward board: admitted in-patients + latest vitals + overdue metrics."""
    return await nurse_service.get_dashboard(db, hospital_id=hospital_id)


@router.get("/admissions/{admission_id}", response_model=NurseAdmissionDetail)
async def get_admission_detail(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """One admitted patient with recent vitals history (for the vitals modal)."""
    try:
        return await nurse_service.get_admission_detail(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post(
    "/admissions/{admission_id}/vitals",
    response_model=VitalReadingItem,
    status_code=status.HTTP_201_CREATED,
)
async def record_vitals(
    admission_id: UUID,
    body: RecordVitalsRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Record a nurse-entered vitals reading (surfaces in the doctor IPD canvas)."""
    try:
        return await nurse_service.record_vitals(
            db,
            admission_id,
            bp=body.bp,
            hr=body.hr,
            spo2=body.spo2,
            temp=body.temp,
            sugar=body.sugar,
            weight=body.weight,
            notes=body.notes,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Nursing tasks (Phase 2) ──────────────────────────────────────────────────


@router.get("/tasks", response_model=list[TaskItem])
async def list_tasks(
    admission_id: UUID | None = Query(default=None),
    task_status: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """List nursing tasks, filterable by admission and status."""
    return await nurse_task_service.list_tasks(db, admission_id=admission_id, status=task_status)


@router.post("/tasks", response_model=TaskItem, status_code=status.HTTP_201_CREATED)
async def create_task(
    body: CreateTaskRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Create a nursing task against an admitted patient."""
    try:
        return await nurse_task_service.create_task(
            db,
            admission_id=UUID(body.admission_id),
            description=body.description,
            task_type=body.task_type,
            priority=body.priority,
            due_at=_parse_dt(body.due_at),
            assigned_to=UUID(body.assigned_to) if body.assigned_to else None,
            created_by=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.patch("/tasks/{task_id}", response_model=TaskItem)
async def update_task(
    task_id: UUID,
    body: UpdateTaskRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Transition a task (pending → in_progress → completed | cancelled)."""
    try:
        return await nurse_task_service.update_task_status(
            db, task_id, body.status, actor=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Shift handover (Phase 2) ─────────────────────────────────────────────────


@router.get("/handovers", response_model=list[HandoverItem])
async def list_handovers(
    ward_id: UUID | None = Query(default=None),
    hospital_id: UUID | None = Query(default=None),
    handover_status: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """List shift handovers, newest first."""
    return await nurse_task_service.list_handovers(
        db, ward_id=ward_id, hospital_id=hospital_id, status=handover_status
    )


@router.post("/handovers", response_model=HandoverItem, status_code=status.HTTP_201_CREATED)
async def create_handover(
    body: CreateHandoverRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Create a shift handover (draft, or submit immediately)."""
    try:
        return await nurse_task_service.create_handover(
            db,
            shift=body.shift,
            situation=body.situation,
            background=body.background,
            assessment=body.assessment,
            recommendation=body.recommendation,
            ward_id=UUID(body.ward_id) if body.ward_id else None,
            hospital_id=UUID(body.hospital_id) if body.hospital_id else None,
            to_nurse_id=UUID(body.to_nurse_id) if body.to_nurse_id else None,
            from_nurse_id=user.user_id if user else None,
            submit=body.submit,
            ai_assisted=body.ai_assisted,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/handovers/ai-draft", response_model=HandoverSBAR)
async def ai_draft_handover(
    body: HandoverDraftRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Suggest an SBAR handover draft from the live ward census (HITL — assistive
    only; the nurse reviews and edits before saving; nothing is persisted here)."""
    try:
        return await nurse_task_service.ai_draft_handover(
            db,
            shift=body.shift,
            ward_id=UUID(body.ward_id) if body.ward_id else None,
            hospital_id=UUID(body.hospital_id) if body.hospital_id else None,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/handovers/{handover_id}/{action}", response_model=HandoverItem)
async def transition_handover(
    handover_id: UUID,
    action: str,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Submit a draft (``submit``) or acknowledge a submitted handover (``acknowledge``)."""
    if action not in ("submit", "acknowledge"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown action")
    try:
        return await nurse_task_service.transition_handover(db, handover_id, action)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Medication Administration Record (Phase 3) ───────────────────────────────


@router.get("/mar", response_model=list[MARAdministration])
async def list_due_meds(
    hospital_id: UUID | None = Query(default=None),
    date: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """Ward-wide 'meds due' list — the med-round view (generates the schedule)."""
    try:
        return await nurse_mar_service.list_due(
            db, hospital_id=hospital_id, on_day=_parse_day(date)
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/admissions/{admission_id}/mar", response_model=AdmissionMAR)
async def get_admission_mar(
    admission_id: UUID,
    date: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Full MAR (drug × time) for one admitted patient on a day."""
    try:
        return await nurse_mar_service.get_admission_mar(db, admission_id, on_day=_parse_day(date))
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/mar/{administration_id}", response_model=MARAdministration)
async def record_administration(
    administration_id: UUID,
    body: RecordAdministrationRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Sign off a scheduled dose (given | held | missed). Held/missed need a reason."""
    try:
        return await nurse_mar_service.record_administration(
            db,
            administration_id,
            action=body.action,
            route=body.route,
            reason=body.reason,
            notes=body.notes,
            actor=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Care plan (Phase 4) ──────────────────────────────────────────────────────


@router.get("/admissions/{admission_id}/care-plan", response_model=list[CarePlanItemOut])
async def list_care_plan(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """List a patient's nursing care-plan checklist."""
    return await nurse_chart_service.list_care_plan(db, admission_id)


@router.post(
    "/admissions/{admission_id}/care-plan",
    response_model=CarePlanItemOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_care_plan_item(
    admission_id: UUID,
    body: AddCarePlanItemRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Add a goal/intervention to the care plan."""
    try:
        return await nurse_chart_service.add_care_plan_item(
            db, admission_id, description=body.description, category=body.category,
            created_by=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.patch("/care-plan/{item_id}", response_model=CarePlanItemOut)
async def update_care_plan_item(
    item_id: UUID,
    body: UpdateCarePlanItemRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Mark a care-plan item open | met | cancelled."""
    try:
        return await nurse_chart_service.update_care_plan_item(db, item_id, body.status)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Intake / Output (Phase 4) ────────────────────────────────────────────────


@router.get("/admissions/{admission_id}/io", response_model=IOSummary)
async def get_io(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Today's intake/output events plus the running balance (ml)."""
    try:
        return await nurse_chart_service.io_summary(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post(
    "/admissions/{admission_id}/io",
    response_model=IOSummary,
    status_code=status.HTTP_201_CREATED,
)
async def record_io(
    admission_id: UUID,
    body: RecordIORequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Record an intake or output measurement, returning the updated summary."""
    try:
        await nurse_chart_service.record_io(
            db, admission_id, kind=body.kind, event_type=body.event_type,
            volume_ml=body.volume_ml, notes=body.notes,
            recorded_by=user.user_id if user else None,
        )
        return await nurse_chart_service.io_summary(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Escalation (Phase 4) ─────────────────────────────────────────────────────


@router.get("/escalations", response_model=list[EscalationOut])
async def list_escalations(
    hospital_id: UUID | None = Query(default=None),
    escalation_status: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """List clinical escalations (newest first), filterable by status."""
    return await nurse_chart_service.list_escalations(
        db, hospital_id=hospital_id, status=escalation_status
    )


@router.post(
    "/admissions/{admission_id}/escalate",
    response_model=EscalationOut,
    status_code=status.HTTP_201_CREATED,
)
async def raise_escalation(
    admission_id: UUID,
    body: RaiseEscalationRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Raise an escalation to the attending (severity auto-grades from vitals)."""
    try:
        return await nurse_chart_service.raise_escalation(
            db, admission_id, reason=body.reason, severity=body.severity,
            raised_by=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/escalations/{escalation_id}/acknowledge", response_model=EscalationOut)
async def acknowledge_escalation(
    escalation_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Acknowledge an open escalation."""
    try:
        return await nurse_chart_service.acknowledge_escalation(
            db, escalation_id, actor=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

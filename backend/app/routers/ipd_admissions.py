"""IPD bed-management & admission endpoints — the in-patient source of truth.

    GET   /api/ipd/wards                          — wards + bed counts
    GET   /api/ipd/beds                           — beds (filter ward/status)
    GET   /api/ipd/bed-board                      — wards with nested beds
    GET   /api/ipd/dashboard                      — command-centre KPI row
    GET   /api/ipd/admissions                     — admission list (worklist feed)
    POST  /api/ipd/admissions                     — admit a patient (admit wizard)
    GET   /api/ipd/admissions/{admission_id}      — admission detail
    PATCH /api/ipd/admissions/{admission_id}/edd  — doctor sets expected discharge date
    POST  /api/ipd/admissions/{admission_id}/transfer  — move to another bed
    POST  /api/ipd/admissions/{admission_id}/discharge — discharge + free bed
    GET   /api/ipd/admissions/{id}/billing-clearance   — balance + claim status (billing gate)
    POST  /api/ipd/admission-requests             — doctor advises admission
    GET   /api/ipd/admission-requests             — the pre-admission queue
    PATCH /api/ipd/admission-requests/{id}         — approve/cancel a request
    GET   /api/ipd/housekeeping/tasks              — turnover queue
    PATCH /api/ipd/housekeeping/tasks/{id}         — pending → in_progress → done
    POST  /api/ipd/admissions/{id}/discharge/initiate   — start the milestone workflow
    PATCH /api/ipd/admissions/{id}/discharge/clearance  — clear a nursing/pharmacy/lab/billing gate
    POST  /api/ipd/admissions/{id}/discharge/finalize   — release the bed + issue gate pass
    POST  /api/ipd/admissions/{id}/discharge-summary/draft — AI draft (SSE, doctor-only)
    POST  /api/ipd/admissions/{id}/discharge-summary/sign  — HITL accept (doctor-only)

Routers stay thin (``routers/CLAUDE.md`` #1): validate input, delegate to
:mod:`app.services.ipd_service` / ``ipd_admission_service`` /
``ipd_housekeeping_service`` / ``ipd_analytics_service`` / ``ipd_discharge_service``,
and map domain errors to HTTP (``ValueError`` → 400, ``LookupError`` → 404).

Auth (G13): every route below is role-gated — see
:func:`app.dependencies.get_current_ipd_read`,
:func:`~app.dependencies.get_current_ipd_write` and
:func:`~app.dependencies.get_current_housekeeping`. Prior to this the whole
router used ``get_optional_user`` (effectively unauthenticated), a pilot
blocker flagged in ``docs/ipd-portal-design.md`` §2.4 (G13). Patient data
here is **clinical**; all mutations are captured by ``AuditMiddleware``
automatically.
"""

from __future__ import annotations

import json
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.ai.prompts import IPD_DISCHARGE_SUMMARY_NABH_SYSTEM
from app.database import get_db
from app.dependencies import (
    CurrentUser,
    get_current_doctor,
    get_current_housekeeping,
    get_current_ipd_read,
    get_current_ipd_write,
    get_current_user,
)
from app.schemas.ipd import (
    AdmissionItem,
    AdmissionRequestCreate,
    AdmissionRequestDecision,
    AdmissionRequestItem,
    BedBoardWard,
    BedItem,
    BillingClearanceStatus,
    ClearanceRequest,
    CreateAdmissionRequest,
    DischargeAdmissionRequest,
    DischargeFinalizeResult,
    DischargeSummaryItem,
    DischargeSummarySignRequest,
    DischargeWorkflowItem,
    FinalizeDischargeRequest,
    HousekeepingTaskItem,
    HousekeepingTaskUpdate,
    IpdDashboard,
    SetEddRequest,
    TransferRequest,
    WardItem,
)
from app.services import (
    ipd_admission_service,
    ipd_analytics_service,
    ipd_discharge_service,
    ipd_housekeeping_service,
    ipd_service,
)

log = structlog.get_logger()

# Which roles may clear each discharge-workflow gate (doc §3.2).
_CLEARANCE_ROLES: dict[str, tuple[str, ...]] = {
    "nursing": ("nurse", "admin"),
    "pharmacy": ("pharmacist", "senior_pharmacist", "admin"),
    "lab": ("lab_technician", "pathologist", "admin"),
    "billing": ("cashier", "billing_exec", "finance", "admin"),
}


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"

router = APIRouter(prefix="/api/ipd", tags=["ipd"])


# ── Wards, beds, board, dashboard ───────────────────────────────────────────

@router.get("/wards", response_model=list[WardItem])
async def list_wards(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> list[dict]:
    """List active wards (optionally for one hospital) with live bed counts."""
    return await ipd_service.list_wards(db, hospital_id=hospital_id)


@router.get("/beds", response_model=list[BedItem])
async def list_beds(
    ward_id: UUID | None = Query(default=None),
    bed_status: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> list[dict]:
    """List beds, filterable by ward and occupancy status."""
    return await ipd_service.list_beds(db, ward_id=ward_id, status=bed_status)


@router.get("/bed-board", response_model=list[BedBoardWard])
async def bed_board(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> list[dict]:
    """Ward/bed board — every ward with its beds nested for a grid view."""
    return await ipd_service.bed_board(db, hospital_id=hospital_id)


@router.get("/dashboard", response_model=IpdDashboard)
async def dashboard(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> dict:
    """Command-centre KPI row: occupancy, census, EDD queues, pending work."""
    return await ipd_analytics_service.dashboard(db, hospital_id=hospital_id)


# ── Admissions ───────────────────────────────────────────────────────────────

@router.get("/admissions", response_model=list[AdmissionItem])
async def list_admissions(
    admission_status: str | None = Query(default=None, alias="status"),
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> list[dict]:
    """List admissions (newest first); filter by status and/or hospital."""
    return await ipd_service.list_admissions(
        db, status=admission_status, hospital_id=hospital_id
    )


@router.post("/admissions", response_model=AdmissionItem, status_code=status.HTTP_201_CREATED)
async def create_admission(
    body: CreateAdmissionRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Admit a patient via the admit wizard, optionally claiming a bed.

    Delegates to ``ipd_admission_service.admit_patient`` so an
    ``admission_request_id`` closes the originating queue entry and
    ``capture_consent`` writes the DPDP consent row atomically with the
    admission — while staying backward-compatible for the Phase-0
    nurse-portal direct-admit payload (no new fields required).
    """
    try:
        return await ipd_admission_service.admit_patient(
            db,
            patient_id=body.patient_id,
            bed_id=body.bed_id,
            attending_doctor_id=body.attending_doctor_id,
            hospital_id=body.hospital_id,
            admission_diagnosis=body.admission_diagnosis,
            encounter_id=body.encounter_id,
            billing_account_id=body.billing_account_id,
            admission_type=body.admission_type,
            admission_source=body.admission_source,
            payer_mode=body.payer_mode,
            expected_discharge_at=body.expected_discharge_at,
            attendant=body.attendant.model_dump() if body.attendant else None,
            admission_request_id=body.admission_request_id,
            capture_consent=body.capture_consent,
            preauth=body.preauth.model_dump() if body.preauth else None,
            created_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/admissions/{admission_id}", response_model=AdmissionItem)
async def get_admission(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> dict:
    """Fetch a single admission with patient / doctor / bed context."""
    try:
        return await ipd_service.get_admission(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.patch("/admissions/{admission_id}/edd", response_model=AdmissionItem)
async def set_expected_discharge_date(
    admission_id: UUID,
    body: SetEddRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_doctor),
) -> dict:
    """Doctor sets/updates the expected discharge date — feeds the EDD
    queue on the command-centre dashboard and the nightly reminder job."""
    try:
        return await ipd_service.set_expected_discharge(
            db, admission_id, body.expected_discharge_at
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/admissions/{admission_id}/transfer", response_model=AdmissionItem)
async def transfer_admission(
    admission_id: UUID,
    body: TransferRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Move an admitted patient to a new bed, releasing the previous bed."""
    try:
        return await ipd_service.transfer_admission(
            db,
            admission_id,
            new_bed_id=body.bed_id,
            reason=body.reason,
            transferred_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/admissions/{admission_id}/discharge", response_model=AdmissionItem)
async def discharge_admission(
    admission_id: UUID,
    body: DischargeAdmissionRequest | None = None,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Discharge an admitted patient and release their bed for turnover."""
    free_bed_to = body.free_bed_to if body else "cleaning"
    discharge_type = body.discharge_type if body else "routine"
    discharge_notes = body.discharge_notes if body else None
    try:
        return await ipd_service.discharge_admission(
            db,
            admission_id,
            free_bed_to=free_bed_to,
            discharge_type=discharge_type,
            discharge_notes=discharge_notes,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Admission requests (G3) ─────────────────────────────────────────────────

@router.post(
    "/admission-requests",
    response_model=AdmissionRequestItem,
    status_code=status.HTTP_201_CREATED,
)
async def create_admission_request(
    body: AdmissionRequestCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_doctor),
) -> dict:
    """A doctor advises admission for a patient — queues a pre-admission request."""
    try:
        return await ipd_admission_service.create_request(
            db,
            patient_id=body.patient_id,
            requested_by=user.doctor_id,
            encounter_id=body.encounter_id,
            urgency=body.urgency,
            preferred_ward_type=body.preferred_ward_type,
            preferred_bed_class=body.preferred_bed_class,
            provisional_diagnosis=body.provisional_diagnosis,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/admission-requests", response_model=list[AdmissionRequestItem])
async def list_admission_requests(
    request_status: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> list[dict]:
    """The pre-admission queue Front Desk / IPD coordinators work."""
    return await ipd_admission_service.list_requests(db, status=request_status)


@router.patch("/admission-requests/{request_id}", response_model=AdmissionRequestItem)
async def decide_admission_request(
    request_id: UUID,
    body: AdmissionRequestDecision,
    decision: str = Query(..., regex="^(approved|cancelled)$"),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Approve or cancel a queued admission request."""
    try:
        return await ipd_admission_service.decide_request(
            db,
            request_id,
            decision=decision,
            decided_by=user.user_id,
            notes=body.notes,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Housekeeping (G5) ────────────────────────────────────────────────────────

@router.get("/housekeeping/tasks", response_model=list[HousekeepingTaskItem])
async def list_housekeeping_tasks(
    task_status: str | None = Query(default=None, alias="status"),
    ward_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_housekeeping),
) -> list[dict]:
    """The bed-turnover queue, newest first."""
    return await ipd_housekeeping_service.list_tasks(db, status=task_status, ward_id=ward_id)


@router.patch("/housekeeping/tasks/{task_id}", response_model=HousekeepingTaskItem)
async def update_housekeeping_task(
    task_id: UUID,
    body: HousekeepingTaskUpdate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_housekeeping),
) -> dict:
    """Move a turnover task pending → in_progress → done (done frees the bed)."""
    try:
        return await ipd_housekeeping_service.update_task(
            db,
            task_id,
            status=body.status,
            assigned_to=body.assigned_to or user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get(
    "/admissions/{admission_id}/billing-clearance", response_model=BillingClearanceStatus
)
async def billing_clearance(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> dict:
    """Outstanding balance + latest claim status — what a cashier checks
    before clearing the discharge billing gate."""
    try:
        return await ipd_admission_service.billing_clearance_status(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Milestone discharge workflow (G6, Phase 3) ──────────────────────────────

@router.post(
    "/admissions/{admission_id}/discharge/initiate",
    response_model=DischargeWorkflowItem,
    status_code=status.HTTP_201_CREATED,
)
async def initiate_discharge(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Start the milestone discharge checklist for an admitted patient."""
    return await ipd_discharge_service.initiate(db, admission_id, initiated_by=user.user_id)


@router.get("/admissions/{admission_id}/discharge", response_model=DischargeWorkflowItem)
async def get_discharge_workflow(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_read),
) -> dict:
    """The discharge checklist's current state — one card per clearance gate."""
    try:
        return await ipd_discharge_service.get_workflow(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.patch(
    "/admissions/{admission_id}/discharge/clearance", response_model=DischargeWorkflowItem
)
async def clear_discharge_gate(
    admission_id: UUID,
    body: ClearanceRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Clear one gate. Each gate is restricted to the team that owns it
    (nursing/pharmacy/lab/billing) — see ``_CLEARANCE_ROLES``. Deliberately
    gated on ``get_current_user`` (not ``get_current_ipd_read``) since the
    pharmacy/lab/billing teams aren't in the general IPD read allow-list."""
    allowed = _CLEARANCE_ROLES.get(body.clearance_type, ())
    if user.role not in allowed:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Only {', '.join(allowed)} may clear the {body.clearance_type} gate",
        )
    try:
        return await ipd_discharge_service.clear(
            db, admission_id, clearance_type=body.clearance_type, cleared_by=user.user_id
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post(
    "/admissions/{admission_id}/discharge/finalize", response_model=DischargeFinalizeResult
)
async def finalize_discharge(
    admission_id: UUID,
    body: FinalizeDischargeRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Release the bed and issue the gate pass — only once every gate is
    cleared and the discharge summary is signed."""
    try:
        result = await ipd_discharge_service.finalize(
            db,
            admission_id,
            discharge_type=body.discharge_type,
            discharge_notes=body.discharge_notes,
            free_bed_to=body.free_bed_to,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    # Feedback ecosystem Phase 2 — best-effort post-discharge survey trigger
    # (journey-assembled IPD instrument). Never raises into the ADT flow.
    from app.services.feedback_service import fire_discharge_completed

    await fire_discharge_completed(db, admission_id)
    return result


@router.post("/admissions/{admission_id}/discharge-summary/draft")
async def draft_discharge_summary(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_doctor),
) -> StreamingResponse:
    """Stream an AI-drafted, NABH-structured discharge summary.

    The draft is persisted only after the stream completes (never
    mid-stream, never as final — HITL hard rule 2); the doctor still must
    call the ``/sign`` endpoint to accept it.
    """
    try:
        context = await ipd_discharge_service.build_discharge_context(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    async def gen():
        accumulated = ""
        try:
            client = get_llm_client()
            async for chunk in client.stream(
                system=IPD_DISCHARGE_SUMMARY_NABH_SYSTEM,
                messages=[{"role": "user", "content": context}],
                max_tokens=1500,
                intent="discharge_summary",
            ):
                accumulated += chunk
                yield _sse({"type": "token", "content": chunk})
            await ipd_discharge_service.draft_summary(db, admission_id, accumulated)
            await db.commit()
            yield _sse({"type": "done"})
        except Exception as exc:  # noqa: BLE001 — surface error to UI
            log.warning("discharge_summary_stream_failed", error=str(exc))
            yield _sse({"type": "error", "message": "AI service unavailable"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/admissions/{admission_id}/discharge-summary/sign", response_model=DischargeSummaryItem
)
async def sign_discharge_summary(
    admission_id: UUID,
    body: DischargeSummarySignRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_doctor),
) -> dict:
    """Doctor accepts/edits the draft — persists ``final_text`` (HITL)."""
    try:
        return await ipd_discharge_service.sign_summary(
            db, admission_id, final_text=body.final_text, signed_by=user.user_id
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

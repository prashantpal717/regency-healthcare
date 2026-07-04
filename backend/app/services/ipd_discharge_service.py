"""Milestone-driven discharge workflow (G6) — the Phase-3 discharge machine.

Discharge is a checklist state machine, not a button: initiate → clear
nursing/pharmacy/lab/billing gates → sign the AI-drafted discharge summary
→ finalize (only once every gate is ``cleared`` and the summary is
``accepted``) — at which point the real bed-release/status-flip in
:mod:`app.services.ipd_service` runs and a gate pass is issued.

Design (per ``services/CLAUDE.md``): no FastAPI imports; domain errors as
``ValueError``/``LookupError``; discharge-summary text is never persisted
as final except through :func:`sign_summary` (HITL hard rule 2).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import (
    Admission,
    Bed,
    ClearanceStatus,
    DischargeSummary,
    DischargeSummaryStatus,
    DischargeWorkflow,
    DischargeWorkflowState,
    Ward,
)
from app.models.medication import Medication, MedicationStatus
from app.models.patient import Patient, Vital
from app.services import ipd_attendant_whatsapp_service, ipd_service

_CLEARANCE_FIELDS = ("nursing", "pharmacy", "lab", "billing")


async def list_pending_clearances(
    db: AsyncSession, *, clearance_type: str
) -> list[dict[str, Any]]:
    """Admissions still waiting on one gate — the pharmacy/lab "pending
    discharge clearances" worklist filter each portal surfaces.

    Raises:
        ValueError: Unknown ``clearance_type``.
    """
    if clearance_type not in _CLEARANCE_FIELDS:
        raise ValueError(f"Unknown clearance type: {clearance_type}")

    status_field = getattr(DischargeWorkflow, f"{clearance_type}_status")
    rows = (
        await db.execute(
            select(DischargeWorkflow, Admission)
            .join(Admission, Admission.id == DischargeWorkflow.admission_id)
            .where(
                status_field == ClearanceStatus.pending,
                DischargeWorkflow.state != DischargeWorkflowState.completed,
            )
            .order_by(DischargeWorkflow.initiated_at.asc())
        )
    ).all()

    out: list[dict[str, Any]] = []
    for wf, adm in rows:
        patient = await db.get(Patient, adm.patient_id)
        bed = await db.get(Bed, adm.bed_id) if adm.bed_id else None
        ward = await db.get(Ward, bed.ward_id) if bed else None
        out.append(
            {
                "admission_id": adm.id,
                "admission_no": adm.admission_no,
                "patient_name": patient.full_name if patient else "Unknown",
                "ward_name": ward.name_en if ward else None,
                "bed_number": bed.bed_number if bed else None,
                "workflow_id": wf.id,
                "workflow_state": wf.state.value,
                "initiated_at": wf.initiated_at,
            }
        )
    return out


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _workflow_dict(wf: DischargeWorkflow) -> dict[str, Any]:
    return {
        "id": wf.id,
        "admission_id": wf.admission_id,
        "state": wf.state.value,
        "initiated_by": wf.initiated_by,
        "initiated_at": wf.initiated_at,
        "nursing_status": wf.nursing_status.value,
        "nursing_cleared_by": wf.nursing_cleared_by,
        "nursing_cleared_at": wf.nursing_cleared_at,
        "pharmacy_status": wf.pharmacy_status.value,
        "pharmacy_cleared_by": wf.pharmacy_cleared_by,
        "pharmacy_cleared_at": wf.pharmacy_cleared_at,
        "lab_status": wf.lab_status.value,
        "lab_cleared_by": wf.lab_cleared_by,
        "lab_cleared_at": wf.lab_cleared_at,
        "billing_status": wf.billing_status.value,
        "billing_cleared_by": wf.billing_cleared_by,
        "billing_cleared_at": wf.billing_cleared_at,
        "gate_pass_no": wf.gate_pass_no,
        "completed_at": wf.completed_at,
    }


def _summary_dict(s: DischargeSummary) -> dict[str, Any]:
    return {
        "id": s.id,
        "admission_id": s.admission_id,
        "ai_draft": s.ai_draft,
        "final_text": s.final_text,
        "status": s.status.value,
        "signed_by": s.signed_by,
        "signed_at": s.signed_at,
        "created_at": s.created_at,
    }


async def _get_workflow_row(db: AsyncSession, admission_id: UUID) -> DischargeWorkflow:
    wf = (
        await db.execute(
            select(DischargeWorkflow).where(DischargeWorkflow.admission_id == admission_id)
        )
    ).scalar_one_or_none()
    if wf is None:
        raise LookupError("Discharge workflow not found — call initiate first")
    return wf


async def build_discharge_context(db: AsyncSession, admission_id: UUID) -> str:
    """Ground the AI discharge-summary draft in the stay's structured data.

    Raises:
        LookupError: Admission not found.
    """
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    patient = await db.get(Patient, adm.patient_id)
    bed = await db.get(Bed, adm.bed_id) if adm.bed_id else None
    ward = await db.get(Ward, bed.ward_id) if bed else None

    meds = (
        await db.execute(
            select(Medication).where(
                Medication.patient_id == adm.patient_id,
                Medication.status == MedicationStatus.active,
            )
        )
    ).scalars().all()
    vitals = (
        await db.execute(
            select(Vital)
            .where(Vital.patient_id == adm.patient_id)
            .order_by(Vital.recorded_at.desc())
            .limit(5)
        )
    ).scalars().all()

    lines = [
        f"Patient: {patient.full_name if patient else 'Unknown'}",
        f"Ward/Bed: {ward.name_en if ward else '—'} / {bed.bed_number if bed else '—'}",
        f"Admission type/source: {adm.admission_type.value if adm.admission_type else '—'} "
        f"/ {adm.admission_source.value if adm.admission_source else '—'}",
        f"Admission diagnosis: {adm.admission_diagnosis or 'Not documented'}",
        f"Admitted: {adm.admitted_at.date().isoformat()}",
        "Expected discharge: "
        + (adm.expected_discharge_at.date().isoformat() if adm.expected_discharge_at else "—"),
        "Active medications: "
        + (", ".join(f"{m.name} ({m.dose}, {m.frequency})" for m in meds) or "None"),
        "Recent vitals: "
        + (
            "; ".join(
                f"{v.recorded_at.date().isoformat()} BP {v.bp_systolic}/{v.bp_diastolic}, "
                f"HR {v.heart_rate}, SpO2 {v.spo2}"
                for v in vitals
            )
            or "None recorded"
        ),
    ]
    return "\n".join(lines)


async def initiate(
    db: AsyncSession, admission_id: UUID, *, initiated_by: UUID | None = None
) -> dict[str, Any]:
    """Start (or re-fetch) the discharge workflow for an admission.

    Idempotent: an admission already mid-workflow returns its existing row
    rather than resetting progress.
    """
    existing = (
        await db.execute(
            select(DischargeWorkflow).where(DischargeWorkflow.admission_id == admission_id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return _workflow_dict(existing)

    wf = DischargeWorkflow(
        admission_id=admission_id,
        state=DischargeWorkflowState.initiated,
        initiated_by=initiated_by,
        initiated_at=_now(),
    )
    db.add(wf)
    await db.flush()
    return _workflow_dict(wf)


async def get_workflow(db: AsyncSession, admission_id: UUID) -> dict[str, Any]:
    wf = await _get_workflow_row(db, admission_id)
    return _workflow_dict(wf)


def _all_cleared(wf: DischargeWorkflow) -> bool:
    return all(
        getattr(wf, f"{field}_status") == ClearanceStatus.cleared for field in _CLEARANCE_FIELDS
    )


async def _mark_ready_and_notify(db: AsyncSession, wf: DischargeWorkflow) -> None:
    """Flip the workflow to ``ready`` and fire the attendant WhatsApp notice
    (D6) — called once, from whichever of clear()/sign_summary() is the
    last step to satisfy both conditions (all gates cleared + summary
    signed)."""
    wf.state = DischargeWorkflowState.ready
    await db.flush()
    admission = await db.get(Admission, wf.admission_id)
    if admission is not None:
        await ipd_attendant_whatsapp_service.notify_discharge_ready(
            db, attendant=admission.attendant, admission_no=admission.admission_no,
        )


async def clear(
    db: AsyncSession,
    admission_id: UUID,
    *,
    clearance_type: str,
    cleared_by: UUID | None,
) -> dict[str, Any]:
    """Clear one gate (nursing/pharmacy/lab/billing).

    Raises:
        LookupError: No workflow for this admission.
        ValueError: Unknown ``clearance_type``, or the workflow is already
            ``completed``.
    """
    if clearance_type not in _CLEARANCE_FIELDS:
        raise ValueError(f"Unknown clearance type: {clearance_type}")
    wf = await _get_workflow_row(db, admission_id)
    if wf.state == DischargeWorkflowState.completed:
        raise ValueError("Discharge is already completed")

    setattr(wf, f"{clearance_type}_status", ClearanceStatus.cleared)
    setattr(wf, f"{clearance_type}_cleared_by", cleared_by)
    setattr(wf, f"{clearance_type}_cleared_at", _now())

    summary = (
        await db.execute(
            select(DischargeSummary).where(DischargeSummary.admission_id == admission_id)
        )
    ).scalar_one_or_none()
    summary_accepted = summary is not None and summary.status == DischargeSummaryStatus.accepted
    if wf.state not in (DischargeWorkflowState.ready, DischargeWorkflowState.completed) and (
        _all_cleared(wf) and summary_accepted
    ):
        await _mark_ready_and_notify(db, wf)

    await db.flush()
    return _workflow_dict(wf)


async def draft_summary(db: AsyncSession, admission_id: UUID, ai_draft: str) -> dict[str, Any]:
    """Persist a freshly-streamed AI draft (called once the SSE stream ends).

    Raises:
        ValueError: The summary is already ``accepted`` (signed summaries
            are immutable, matching the SOAP-note convention).
    """
    summary = (
        await db.execute(
            select(DischargeSummary).where(DischargeSummary.admission_id == admission_id)
        )
    ).scalar_one_or_none()
    if summary is not None:
        if summary.status == DischargeSummaryStatus.accepted:
            raise ValueError("Discharge summary is already signed")
        summary.ai_draft = ai_draft
    else:
        summary = DischargeSummary(
            admission_id=admission_id, ai_draft=ai_draft, status=DischargeSummaryStatus.draft
        )
        db.add(summary)
    await db.flush()
    return _summary_dict(summary)


async def sign_summary(
    db: AsyncSession, admission_id: UUID, *, final_text: str, signed_by: UUID | None
) -> dict[str, Any]:
    """Doctor accepts/edits the draft — this is the only path that sets
    ``final_text`` (HITL hard rule 2: AI output is never auto-saved)."""
    summary = (
        await db.execute(
            select(DischargeSummary).where(DischargeSummary.admission_id == admission_id)
        )
    ).scalar_one_or_none()
    if summary is None:
        summary = DischargeSummary(admission_id=admission_id)
        db.add(summary)
    summary.final_text = final_text
    summary.status = DischargeSummaryStatus.accepted
    summary.signed_by = signed_by
    summary.signed_at = _now()
    await db.flush()

    wf = (
        await db.execute(
            select(DischargeWorkflow).where(DischargeWorkflow.admission_id == admission_id)
        )
    ).scalar_one_or_none()
    if (
        wf is not None
        and wf.state not in (DischargeWorkflowState.ready, DischargeWorkflowState.completed)
        and _all_cleared(wf)
    ):
        await _mark_ready_and_notify(db, wf)

    return _summary_dict(summary)


async def _next_gate_pass_no(db: AsyncSession) -> str:
    year = date.today().strftime("%y")
    prefix = f"GP-{year}-"
    count = (
        await db.scalar(
            select(func.count(DischargeWorkflow.id)).where(
                DischargeWorkflow.gate_pass_no.like(f"{prefix}%")
            )
        )
        or 0
    )
    return f"{prefix}{count + 1:06d}"


async def finalize(
    db: AsyncSession,
    admission_id: UUID,
    *,
    discharge_type: str = "routine",
    discharge_notes: str | None = None,
    free_bed_to: str = "cleaning",
) -> dict[str, Any]:
    """Finalize the discharge — the only path that releases the bed for a
    workflow-backed discharge.

    Raises:
        LookupError: No workflow for this admission.
        ValueError: A clearance gate is still ``pending``, or the discharge
            summary has not been signed (``accepted``).
    """
    wf = await _get_workflow_row(db, admission_id)
    if wf.state == DischargeWorkflowState.completed:
        raise ValueError("Discharge is already completed")
    if not _all_cleared(wf):
        pending = [
            f for f in _CLEARANCE_FIELDS
            if getattr(wf, f"{f}_status") != ClearanceStatus.cleared
        ]
        raise ValueError(f"Pending clearances: {', '.join(pending)}")

    summary = (
        await db.execute(
            select(DischargeSummary).where(DischargeSummary.admission_id == admission_id)
        )
    ).scalar_one_or_none()
    if summary is None or summary.status != DischargeSummaryStatus.accepted:
        raise ValueError("Discharge summary must be signed before finalizing")

    admission = await ipd_service.discharge_admission(
        db,
        admission_id,
        free_bed_to=free_bed_to,
        discharge_type=discharge_type,
        discharge_notes=discharge_notes,
    )

    wf.gate_pass_no = await _next_gate_pass_no(db)
    wf.state = DischargeWorkflowState.completed
    wf.completed_at = _now()
    await db.flush()

    return {**admission, "gate_pass_no": wf.gate_pass_no}

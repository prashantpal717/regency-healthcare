"""Blood Bank — clinical transfusion loop (Phase 2).

Vendor-agnostic business logic for the request → crossmatch → issue →
transfusion → haemovigilance pipeline:

    create_request     — a clinician requests N units for a recipient.
    reserve_units      — auto-pick FEFO, ABO/Rh-COMPATIBLE available units and
                         open a pending crossmatch per unit (units → reserved).
    enter_crossmatch   — technician records method + result for a unit.
    review_crossmatch  — officer HITL gate: accept a compatible crossmatch
                         (unit → crossmatched) or reject (unit → available).
    issue_unit         — hand out a crossmatch-cleared unit (unit → issued),
                         open a transfusion record, post the billing charge.
    start/complete     — bedside administration (unit → transfused on complete).
    report_reaction    — adverse-reaction (haemovigilance) record.

Compatibility is enforced at reservation (``is_compatible``) AND re-gated by the
human crossmatch review — a unit is never issuable without an officer's
sign-off. No FastAPI imports; mutations append append-only ``audit_logs`` rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.billing_account import Charge, ChargeSource
from app.models.blood_bank import (
    BloodCrossmatch,
    BloodRequest,
    BloodRequestStatus,
    BloodTransfusion,
    BloodUnit,
    BloodUnitStatus,
    ComponentType,
    CrossmatchMethod,
    CrossmatchResult,
    CrossmatchStatus,
    ReactionSeverity,
    ReactionType,
    RequestPriority,
    TransfusionReaction,
    TransfusionStatus,
)
from app.models.invoice import LineItemCategory
from app.models.patient import Patient

log = structlog.get_logger()

# ── Component classes for compatibility rules ─────────────────────────────────
_RBC_COMPONENTS = {ComponentType.whole_blood, ComponentType.prbc}
_PLASMA_COMPONENTS = {ComponentType.ffp, ComponentType.cryoprecipitate}
# platelet / prp → ABO-compatible (RBC-style), Rh not enforced.

# Recipient ABO → acceptable donor ABO for red-cell products.
_RBC_ABO: dict[str, set[str]] = {
    "O": {"O"},
    "A": {"A", "O"},
    "B": {"B", "O"},
    "AB": {"A", "B", "AB", "O"},
}
# Recipient ABO → acceptable donor ABO for plasma products (the reverse rule).
_PLASMA_ABO: dict[str, set[str]] = {
    "O": {"O", "A", "B", "AB"},
    "A": {"A", "AB"},
    "B": {"B", "AB"},
    "AB": {"AB"},
}

# Per-component processing/issue fee in integer paise (E1 money invariant).
PROCESSING_FEE_PAISE: dict[ComponentType, int] = {
    ComponentType.whole_blood: 150000,
    ComponentType.prbc: 150000,
    ComponentType.ffp: 120000,
    ComponentType.platelet: 110000,
    ComponentType.cryoprecipitate: 100000,
    ComponentType.prp: 90000,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _split_group(group: str) -> tuple[str, str]:
    """Split a group code like ``AB+`` into ``("AB", "+")``."""
    g = group.value if hasattr(group, "value") else str(group)
    return g[:-1], g[-1]


def is_compatible(recipient: str, donor: str, component: ComponentType) -> bool:
    """Return True if a ``donor``-group unit may be given to a ``recipient``.

    - Red cells (whole blood / PRBC): recipient-ABO must accept donor-ABO, and
      an Rh-negative recipient may only receive Rh-negative.
    - Plasma (FFP / cryo): the reverse ABO rule; Rh is not enforced.
    - Platelets / PRP: ABO-compatible (red-cell rule), Rh not enforced.
    """
    r_abo, r_rh = _split_group(recipient)
    d_abo, d_rh = _split_group(donor)

    if component in _PLASMA_COMPONENTS:
        return d_abo in _PLASMA_ABO.get(r_abo, set())

    # Red cells + platelets use the red-cell ABO table.
    if d_abo not in _RBC_ABO.get(r_abo, set()):
        return False
    # Rh only enforced for red-cell products.
    if component in _RBC_COMPONENTS and r_rh == "-" and d_rh == "+":
        return False
    return True


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_type: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


async def _next_code(db: AsyncSession, model: Any, prefix: str) -> str:
    count = (await db.execute(select(func.count(model.id)))).scalar_one()
    return f"{prefix}-{count + 1:06d}"


# ── Requests ──────────────────────────────────────────────────────────────────


async def create_request(
    db: AsyncSession, *, data: dict[str, Any], user_id: Optional[UUID] = None
) -> BloodRequest:
    """Raise a clinical blood request for a recipient patient."""
    patient = (
        await db.execute(select(Patient).where(Patient.id == data["patient_id"]))
    ).scalar_one_or_none()
    if patient is None:
        raise LookupError("Patient not found")

    request = BloodRequest(
        request_code=await _next_code(db, BloodRequest, "REQ"),
        patient_id=patient.id,
        ordered_by=data.get("ordered_by"),
        hospital_id=data.get("hospital_id"),
        component_type=data["component_type"],
        blood_group=data["blood_group"],
        units_required=data.get("units_required", 1),
        priority=data.get("priority", RequestPriority.routine),
        indication=data.get("indication"),
        required_by=data.get("required_by"),
        account_id=data.get("account_id"),
        notes=data.get("notes"),
        status=BloodRequestStatus.pending,
        created_by=user_id,
    )
    db.add(request)
    await db.flush()
    _audit(
        db,
        user_id=user_id,
        action="blood_bank.request.create",
        resource_type="blood_request",
        resource_id=request.id,
        metadata={"request_code": request.request_code, "units": request.units_required},
    )
    await db.commit()
    log.info("blood_request_created", request_id=str(request.id))
    return request


async def reserve_units(
    db: AsyncSession, *, request_id: UUID, user_id: Optional[UUID] = None
) -> dict[str, Any]:
    """Auto-reserve FEFO, ABO/Rh-compatible available units for a request.

    Reserves up to the still-needed quantity, flips each unit to ``reserved``,
    and opens a pending crossmatch per unit. Raises ``ValueError`` if no
    compatible stock is available.
    """
    request = await _get_request(db, request_id)
    if request.status in (BloodRequestStatus.fulfilled, BloodRequestStatus.cancelled):
        raise ValueError(f"Cannot reserve against a '{request.status.value}' request")

    already = await _count_active_units(db, request_id)
    needed = request.units_required - already
    if needed <= 0:
        raise ValueError("Request already has enough units reserved/issued")

    candidates = list(
        (
            await db.execute(
                select(BloodUnit)
                .where(
                    BloodUnit.component_type == request.component_type,
                    BloodUnit.status == BloodUnitStatus.available,
                )
                .order_by(BloodUnit.expiry_date.asc())
            )
        ).scalars().all()
    )

    reserved = 0
    for unit in candidates:
        if reserved >= needed:
            break
        if not is_compatible(request.blood_group, unit.blood_group, request.component_type):
            continue
        unit.status = BloodUnitStatus.reserved
        db.add(
            BloodCrossmatch(
                request_id=request.id,
                unit_id=unit.id,
                patient_id=request.patient_id,
                method=CrossmatchMethod.immediate_spin,
                result=CrossmatchResult.pending,
                status=CrossmatchStatus.pending,
            )
        )
        reserved += 1

    if reserved == 0:
        raise ValueError("No compatible units available in stock")

    if request.status == BloodRequestStatus.pending:
        request.status = BloodRequestStatus.reserved

    _audit(
        db,
        user_id=user_id,
        action="blood_bank.request.reserve",
        resource_type="blood_request",
        resource_id=request.id,
        metadata={"reserved": reserved},
    )
    await db.commit()
    log.info("blood_units_reserved", request_id=str(request_id), n=reserved)
    return {"reserved": reserved}


# ── Crossmatch (HITL release gate) ────────────────────────────────────────────


async def enter_crossmatch(
    db: AsyncSession,
    *,
    crossmatch_id: UUID,
    method: CrossmatchMethod,
    result: CrossmatchResult,
    remarks: Optional[str] = None,
    user_id: Optional[UUID] = None,
) -> BloodCrossmatch:
    """Technician records the crossmatch method + result (awaits officer review)."""
    xm = await _get_crossmatch(db, crossmatch_id)
    if xm.status != CrossmatchStatus.pending:
        raise ValueError("Crossmatch already reviewed")
    if result == CrossmatchResult.pending:
        raise ValueError("A crossmatch result must be compatible or incompatible")
    xm.method = method
    xm.result = result
    xm.crossmatched_by = user_id
    xm.crossmatched_at = _now()
    if remarks is not None:
        xm.remarks = remarks
    _audit(
        db,
        user_id=user_id,
        action="blood_bank.crossmatch.enter",
        resource_type="blood_crossmatch",
        resource_id=xm.id,
        metadata={"result": result.value},
    )
    await db.commit()
    return xm


async def review_crossmatch(
    db: AsyncSession,
    *,
    crossmatch_id: UUID,
    action: str,
    remarks: Optional[str] = None,
    user_id: Optional[UUID] = None,
) -> BloodCrossmatch:
    """Officer HITL gate for a crossmatch.

    ``action`` = ``accept`` (requires a compatible result; unit → crossmatched)
    | ``reject`` (unit released back to ``available``). An incompatible
    crossmatch can never be accepted.
    """
    if action not in ("accept", "reject"):
        raise ValueError("action must be 'accept' or 'reject'")
    xm = await _get_crossmatch(db, crossmatch_id)
    if xm.status != CrossmatchStatus.pending:
        raise ValueError("Crossmatch already reviewed")
    if xm.result == CrossmatchResult.pending:
        raise ValueError("Enter the crossmatch result before review")

    unit = await _get_unit(db, xm.unit_id)
    now = _now()

    if action == "accept":
        if xm.result != CrossmatchResult.compatible:
            raise ValueError("Cannot release an incompatible crossmatch — reject it")
        xm.status = CrossmatchStatus.reviewed
        unit.status = BloodUnitStatus.crossmatched
        request = await _get_request(db, xm.request_id)
        if request.status in (BloodRequestStatus.reserved, BloodRequestStatus.pending):
            request.status = BloodRequestStatus.crossmatched
    else:  # reject — release the unit back to stock
        xm.status = CrossmatchStatus.rejected
        if unit.status in (BloodUnitStatus.reserved, BloodUnitStatus.crossmatched):
            unit.status = BloodUnitStatus.available

    xm.reviewed_by = user_id
    xm.reviewed_at = now
    if remarks is not None:
        xm.remarks = remarks

    _audit(
        db,
        user_id=user_id,
        action=f"blood_bank.crossmatch.{action}",
        resource_type="blood_crossmatch",
        resource_id=xm.id,
        metadata={"result": xm.result.value},
    )
    await db.commit()
    log.info("blood_crossmatch_reviewed", crossmatch_id=str(crossmatch_id), action=action)
    return xm


# ── Issue + transfusion ───────────────────────────────────────────────────────


async def issue_unit(
    db: AsyncSession, *, crossmatch_id: UUID, user_id: Optional[UUID] = None
) -> BloodTransfusion:
    """Issue a crossmatch-cleared unit: open a transfusion + post the charge."""
    xm = await _get_crossmatch(db, crossmatch_id)
    if xm.status != CrossmatchStatus.reviewed:
        raise ValueError("Unit must pass crossmatch review before issue")
    unit = await _get_unit(db, xm.unit_id)
    if unit.status != BloodUnitStatus.crossmatched:
        raise ValueError(f"Unit is not issuable (status: {unit.status.value})")

    request = await _get_request(db, xm.request_id)
    now = _now()
    fee = PROCESSING_FEE_PAISE.get(unit.component_type)

    transfusion = BloodTransfusion(
        transfusion_code=await _next_code(db, BloodTransfusion, "TXN"),
        request_id=request.id,
        unit_id=unit.id,
        patient_id=request.patient_id,
        status=TransfusionStatus.issued,
        issued_by=user_id,
        issued_at=now,
        charge_paise=fee,
    )
    db.add(transfusion)
    unit.status = BloodUnitStatus.issued

    # Post the processing charge to the request's billing account, if any.
    if request.account_id and fee:
        db.add(
            Charge(
                account_id=request.account_id,
                source=ChargeSource.blood_bank,
                description=f"Blood unit {unit.unit_number} ({unit.component_type.value}, {unit.blood_group.value})",
                category=LineItemCategory.procedure,
                quantity=1,
                unit_price_paise=fee,
                total_paise=fee,
                posted_by=user_id,
            )
        )

    # Roll up the request status.
    await db.flush()
    issued_count = await _count_units_in_status(db, request.id, BloodUnitStatus.issued)
    transfused_count = await _count_units_in_status(db, request.id, BloodUnitStatus.transfused)
    if issued_count + transfused_count >= request.units_required:
        request.status = BloodRequestStatus.fulfilled
    else:
        request.status = BloodRequestStatus.issued

    _audit(
        db,
        user_id=user_id,
        action="blood_bank.unit.issue",
        resource_type="blood_transfusion",
        resource_id=transfusion.id,
        metadata={"unit": unit.unit_number, "charge_paise": fee},
    )
    await db.commit()
    log.info("blood_unit_issued", transfusion_id=str(transfusion.id))
    return transfusion


async def update_transfusion(
    db: AsyncSession,
    *,
    transfusion_id: UUID,
    action: str,
    user_id: Optional[UUID] = None,
) -> BloodTransfusion:
    """Advance a bedside transfusion: ``start`` | ``complete`` | ``stop``.

    On ``complete`` the unit is marked ``transfused`` (terminal).
    """
    if action not in ("start", "complete", "stop"):
        raise ValueError("action must be 'start', 'complete' or 'stop'")
    txn = (
        await db.execute(select(BloodTransfusion).where(BloodTransfusion.id == transfusion_id))
    ).scalar_one_or_none()
    if txn is None:
        raise LookupError("Transfusion not found")
    now = _now()

    if action == "start":
        if txn.status != TransfusionStatus.issued:
            raise ValueError("Only an issued transfusion can be started")
        txn.status = TransfusionStatus.started
        txn.started_at = now
        txn.administered_by = user_id
    elif action == "complete":
        if txn.status not in (TransfusionStatus.issued, TransfusionStatus.started):
            raise ValueError("Only an in-progress transfusion can be completed")
        txn.status = TransfusionStatus.completed
        txn.completed_at = now
        unit = await _get_unit(db, txn.unit_id)
        unit.status = BloodUnitStatus.transfused
    else:  # stop
        txn.status = TransfusionStatus.stopped

    _audit(
        db,
        user_id=user_id,
        action=f"blood_bank.transfusion.{action}",
        resource_type="blood_transfusion",
        resource_id=txn.id,
    )
    await db.commit()
    log.info("blood_transfusion_updated", transfusion_id=str(transfusion_id), action=action)
    return txn


async def report_reaction(
    db: AsyncSession,
    *,
    transfusion_id: UUID,
    reaction_type: ReactionType,
    severity: ReactionSeverity,
    symptoms: Optional[str] = None,
    action_taken: Optional[str] = None,
    user_id: Optional[UUID] = None,
) -> TransfusionReaction:
    """Record a transfusion adverse reaction (haemovigilance).

    Reporting a reaction halts the transfusion (``stopped``) — a reaction
    always interrupts administration pending clinical review.
    """
    txn = (
        await db.execute(select(BloodTransfusion).where(BloodTransfusion.id == transfusion_id))
    ).scalar_one_or_none()
    if txn is None:
        raise LookupError("Transfusion not found")
    now = _now()
    reaction = TransfusionReaction(
        transfusion_id=txn.id,
        patient_id=txn.patient_id,
        reaction_type=reaction_type,
        severity=severity,
        onset_at=now,
        symptoms=symptoms,
        action_taken=action_taken,
        reported_by=user_id,
        reported_at=now,
    )
    db.add(reaction)
    if txn.status in (TransfusionStatus.issued, TransfusionStatus.started):
        txn.status = TransfusionStatus.stopped
    _audit(
        db,
        user_id=user_id,
        action="blood_bank.transfusion.reaction",
        resource_type="transfusion_reaction",
        resource_id=reaction.id,
        metadata={"type": reaction_type.value, "severity": severity.value},
    )
    await db.commit()
    log.info("blood_transfusion_reaction", transfusion_id=str(transfusion_id), severity=severity.value)
    return reaction


# ── Reads ─────────────────────────────────────────────────────────────────────


async def list_requests(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    status: Optional[str] = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    """List blood requests (emergency first, then newest) with recipient name."""
    stmt = (
        select(BloodRequest, Patient.full_name)
        .join(Patient, BloodRequest.patient_id == Patient.id)
    )
    if hospital_id:
        stmt = stmt.where(BloodRequest.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(BloodRequest.status == status)
    stmt = stmt.order_by(BloodRequest.created_at.desc()).offset((page - 1) * size).limit(size)
    rows = (await db.execute(stmt)).all()
    out: list[dict[str, Any]] = []
    for req, patient_name in rows:
        out.append(
            {
                "id": req.id,
                "request_code": req.request_code,
                "patient_id": req.patient_id,
                "patient_name": patient_name,
                "component_type": req.component_type,
                "blood_group": req.blood_group,
                "units_required": req.units_required,
                "priority": req.priority,
                "status": req.status,
                "indication": req.indication,
                "required_by": req.required_by,
                "created_at": req.created_at,
            }
        )
    return out


async def list_patient_requests(
    db: AsyncSession, patient_id: UUID
) -> list[dict[str, Any]]:
    """Patient-facing list of the recipient's blood requests + issue progress."""
    reqs = list(
        (
            await db.execute(
                select(BloodRequest)
                .where(BloodRequest.patient_id == patient_id)
                .order_by(BloodRequest.created_at.desc())
            )
        ).scalars().all()
    )
    out: list[dict[str, Any]] = []
    for req in reqs:
        units_issued = (
            await db.execute(
                select(func.count(BloodTransfusion.id)).where(
                    BloodTransfusion.request_id == req.id
                )
            )
        ).scalar_one()
        out.append(
            {
                "request_code": req.request_code,
                "component_type": req.component_type,
                "blood_group": req.blood_group,
                "units_required": req.units_required,
                "units_issued": units_issued,
                "priority": req.priority,
                "status": req.status,
                "created_at": req.created_at,
            }
        )
    return out


async def get_request_detail(db: AsyncSession, request_id: UUID) -> dict[str, Any]:
    """Full request view — recipient, reserved units + crossmatches, transfusions."""
    request = await _get_request(db, request_id)
    patient = (
        await db.execute(select(Patient).where(Patient.id == request.patient_id))
    ).scalar_one_or_none()

    xms = list(
        (
            await db.execute(
                select(BloodCrossmatch, BloodUnit)
                .join(BloodUnit, BloodCrossmatch.unit_id == BloodUnit.id)
                .where(BloodCrossmatch.request_id == request_id)
                .order_by(BloodCrossmatch.created_at.asc())
            )
        ).all()
    )
    crossmatches = [
        {
            "id": xm.id,
            "unit_id": xm.unit_id,
            "unit_number": unit.unit_number,
            "unit_group": unit.blood_group,
            "unit_status": unit.status,
            "component_type": unit.component_type,
            "method": xm.method,
            "result": xm.result,
            "status": xm.status,
            "remarks": xm.remarks,
        }
        for xm, unit in xms
    ]

    txns = list(
        (
            await db.execute(
                select(BloodTransfusion, BloodUnit)
                .join(BloodUnit, BloodTransfusion.unit_id == BloodUnit.id)
                .where(BloodTransfusion.request_id == request_id)
                .order_by(BloodTransfusion.created_at.asc())
            )
        ).all()
    )
    transfusions = []
    for txn, unit in txns:
        reactions = list(
            (
                await db.execute(
                    select(TransfusionReaction).where(TransfusionReaction.transfusion_id == txn.id)
                )
            ).scalars().all()
        )
        transfusions.append(
            {
                "id": txn.id,
                "transfusion_code": txn.transfusion_code,
                "unit_id": txn.unit_id,
                "unit_number": unit.unit_number,
                "status": txn.status,
                "issued_at": txn.issued_at,
                "started_at": txn.started_at,
                "completed_at": txn.completed_at,
                "charge_paise": txn.charge_paise,
                "reactions": [
                    {
                        "id": r.id,
                        "reaction_type": r.reaction_type,
                        "severity": r.severity,
                        "symptoms": r.symptoms,
                        "action_taken": r.action_taken,
                        "onset_at": r.onset_at,
                    }
                    for r in reactions
                ],
            }
        )

    return {
        "id": request.id,
        "request_code": request.request_code,
        "patient_id": request.patient_id,
        "patient_name": patient.full_name if patient else None,
        "patient_group": patient.blood_group if patient else None,
        "ordered_by": request.ordered_by,
        "hospital_id": request.hospital_id,
        "component_type": request.component_type,
        "blood_group": request.blood_group,
        "units_required": request.units_required,
        "priority": request.priority,
        "status": request.status,
        "indication": request.indication,
        "required_by": request.required_by,
        "account_id": request.account_id,
        "notes": request.notes,
        "created_at": request.created_at,
        "crossmatches": crossmatches,
        "transfusions": transfusions,
    }


# ── Internal helpers ──────────────────────────────────────────────────────────


async def request_id_for_transfusion(db: AsyncSession, transfusion_id: UUID) -> UUID:
    """Resolve the parent request id for a transfusion (router convenience)."""
    txn = (
        await db.execute(
            select(BloodTransfusion).where(BloodTransfusion.id == transfusion_id)
        )
    ).scalar_one_or_none()
    if txn is None:
        raise LookupError("Transfusion not found")
    return txn.request_id


async def _get_request(db: AsyncSession, request_id: UUID) -> BloodRequest:
    req = (
        await db.execute(select(BloodRequest).where(BloodRequest.id == request_id))
    ).scalar_one_or_none()
    if req is None:
        raise LookupError("Blood request not found")
    return req


async def _get_crossmatch(db: AsyncSession, crossmatch_id: UUID) -> BloodCrossmatch:
    xm = (
        await db.execute(select(BloodCrossmatch).where(BloodCrossmatch.id == crossmatch_id))
    ).scalar_one_or_none()
    if xm is None:
        raise LookupError("Crossmatch not found")
    return xm


async def _get_unit(db: AsyncSession, unit_id: UUID) -> BloodUnit:
    unit = (
        await db.execute(select(BloodUnit).where(BloodUnit.id == unit_id))
    ).scalar_one_or_none()
    if unit is None:
        raise LookupError("Blood unit not found")
    return unit


async def _count_units_in_status(
    db: AsyncSession, request_id: UUID, status: BloodUnitStatus
) -> int:
    """Count units linked to a request (via its crossmatches) in a given status."""
    return (
        await db.execute(
            select(func.count(BloodUnit.id))
            .select_from(BloodCrossmatch)
            .join(BloodUnit, BloodCrossmatch.unit_id == BloodUnit.id)
            .where(BloodCrossmatch.request_id == request_id, BloodUnit.status == status)
        )
    ).scalar_one()


async def _count_active_units(db: AsyncSession, request_id: UUID) -> int:
    """Units still working toward this request (reserved/crossmatched/issued/transfused)."""
    active = (
        BloodUnitStatus.reserved,
        BloodUnitStatus.crossmatched,
        BloodUnitStatus.issued,
        BloodUnitStatus.transfused,
    )
    return (
        await db.execute(
            select(func.count(BloodUnit.id))
            .select_from(BloodCrossmatch)
            .join(BloodUnit, BloodCrossmatch.unit_id == BloodUnit.id)
            .where(BloodCrossmatch.request_id == request_id, BloodUnit.status.in_(active))
        )
    ).scalar_one()

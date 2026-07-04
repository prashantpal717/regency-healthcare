"""Pharmacy portal endpoints.

Two surfaces:

1. **Legacy flat queue** (kept for backward compat with the original
   simple pharmacist dashboard)::

       GET   /api/pharmacy/queue
       PATCH /api/pharmacy/fulfillments/{id}/status
       GET   /api/pharmacy/discharge-clearances (Phase 3 — IPD discharge gate)

2. **Pharmacy MVP** (B2 — 3-lane queue, guided dispensing, auto-invoice,
   auto-token, patient tracking)::

       GET   /api/pharmacy/queue/lanes
       GET   /api/pharmacy/orders/{id}
       POST  /api/pharmacy/orders/{id}/pick
       POST  /api/pharmacy/orders/{id}/verify-item
       POST  /api/pharmacy/orders/{id}/complete
       POST  /api/pharmacy/orders/{id}/cancel
       GET   /api/pharmacy/orders/{id}/tracking
       GET   /api/pharmacy/counters

Routers stay thin (per backend CLAUDE.md hard rule #1): everything
substantive lives in :mod:`app.services.pharmacy_service` and
:mod:`app.services.prescription_service`. Auth uses
``get_optional_user`` so audit rows carry a user_id when a staff token
is present, matching the existing admin-portal pattern of front-end
``<AdminGuard>`` + open backend endpoints.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_optional_user
from app.schemas.ipd import DischargeClearanceQueueItem
from app.schemas.pharmacy import (
    AuditLogPage,
    CancelOrderRequest,
    CompleteOrderResponse,
    CounterDisplayResponse,
    EmergencyOrderRequest,
    InventoryAlert,
    InventoryRow,
    InventorySummary,
    LaneQueueResponse,
    OrderDetail,
    PatientTrackingResponse,
    ProposeSubstitutionRequest,
    PurchaseRequestCreate,
    PurchaseRequestDetail,
    SubstitutionDetail,
    SubstitutionSuggestion,
    ValidationRunResponse,
    VerifyItemRequest,
    VerifyItemResponse,
)
from app.services import ipd_discharge_service, pharmacy_service, prescription_service

router = APIRouter(prefix="/api/pharmacy", tags=["pharmacy"])


# ── Legacy endpoints (kept) ──────────────────────────────────────────────


@router.get("/summary")
async def pharmacy_summary(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Top-strip KPI summary for the legacy pharmacy dashboard.

    The MVP rewrite removed this route by accident — the front-end
    ``/pharmacy`` page still polls it every 30 s to populate the
    SKUs / pending-refills / dispensed-today / low-stock / expiring-30d
    cards across all tabs (Live Queue / Inventory / Refills / Legacy
    Queue). Without it the cards spin forever. See ``CODE_DOCUMENTATION_REPORT.md
    §M16`` for the bug history.

    The implementation reuses :func:`pharmacy_service.get_inventory_summary`
    for the FEFO-aware counts (SKU / low / near-expiry) so a single
    accounting change propagates everywhere.
    """
    return await pharmacy_service.get_legacy_summary(db, hospital_id)


@router.get("/queue")
async def pharmacy_queue(
    hospital_id: UUID | None = Query(None),
    fulfillment_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Flat pharmacy queue — original pre-MVP endpoint."""
    return await prescription_service.get_pharmacy_queue(
        db, hospital_id, fulfillment_status, page, size
    )


@router.patch("/fulfillments/{fulfillment_id}/status", status_code=status.HTTP_204_NO_CONTENT)
async def update_fulfillment(
    fulfillment_id: UUID,
    new_status: str = Body(..., embed=True),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Legacy status transition — used by the original pharmacist UI."""
    ok = await prescription_service.update_fulfillment_status(fulfillment_id, new_status, db)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fulfillment not found")


# ── IPD discharge clearances (Phase 3, G6 hook) ──────────────────────────


@router.get("/discharge-clearances", response_model=list[DischargeClearanceQueueItem])
async def discharge_clearances(
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_optional_user),
) -> list[dict]:
    """Admissions waiting on the pharmacy gate before they can discharge —
    returns/credits should clear before the final bill (doc §3.1)."""
    return await ipd_discharge_service.list_pending_clearances(db, clearance_type="pharmacy")


# ── Pharmacy MVP — lane queue ────────────────────────────────────────────


@router.get("/queue/lanes", response_model=LaneQueueResponse)
async def queue_lanes(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> LaneQueueResponse:
    """Return the queue grouped into P1 / P2 / P3 lanes for the new dashboard.

    Polled every 5s by the frontend. Auto-backfills lane + priority_score
    on legacy rows so the dashboard renders pre-existing fulfillments
    without a one-off migration script.
    """
    payload = await pharmacy_service.get_lane_grouped_queue(db, hospital_id=hospital_id)
    return LaneQueueResponse.model_validate(payload)


# ── Pharmacy MVP — dispensing workflow ────────────────────────────────────


@router.get("/orders/{fulfillment_id}", response_model=OrderDetail)
async def order_detail(
    fulfillment_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> OrderDetail:
    """Full order payload for the dispensing screen (items + FEFO batches)."""
    payload = await pharmacy_service.get_order_detail(db, fulfillment_id)
    if payload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return OrderDetail.model_validate(payload)


@router.post("/orders/{fulfillment_id}/pick", response_model=OrderDetail)
async def order_pick(
    fulfillment_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> OrderDetail:
    """Pharmacist picks an order → status in_preparation, reserves stock."""
    try:
        payload = await pharmacy_service.pick_order(
            db, fulfillment_id, user.user_id if user else None
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return OrderDetail.model_validate(payload)


@router.post("/orders/{fulfillment_id}/verify-item", response_model=VerifyItemResponse)
async def order_verify_item(
    fulfillment_id: UUID,
    body: VerifyItemRequest,
    db: AsyncSession = Depends(get_db),
) -> VerifyItemResponse:
    """Confirm a scanned/typed code matches the expected drug for one item.

    Stateless — the dispensing UI tracks per-item verification client-side.
    Returns the FEFO batch + near-expiry flag for the check-mark + label.
    """
    try:
        payload = await pharmacy_service.verify_item_scan(
            db,
            fulfillment_id,
            item_id=body.item_id,
            barcode=body.barcode,
            drug_code=body.drug_code,
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return VerifyItemResponse.model_validate(payload)


@router.post("/orders/{fulfillment_id}/complete", response_model=CompleteOrderResponse)
async def order_complete(
    fulfillment_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> CompleteOrderResponse:
    """Finalise the order — decrements stock, generates invoice + token."""
    try:
        payload = await pharmacy_service.complete_dispensing(
            db, fulfillment_id, user.user_id if user else None
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return CompleteOrderResponse.model_validate(payload)


@router.post("/orders/{fulfillment_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def order_cancel(
    fulfillment_id: UUID,
    body: CancelOrderRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> None:
    """Cancel an in-flight order and roll back any FEFO reservations."""
    try:
        await pharmacy_service.cancel_order(
            db, fulfillment_id,
            reason=body.reason,
            user_id=user.user_id if user else None,
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


# ── Patient-facing tracking + helper ─────────────────────────────────────


@router.get("/orders/{fulfillment_id}/tracking", response_model=PatientTrackingResponse)
async def order_tracking(
    fulfillment_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> PatientTrackingResponse:
    """Patient-facing order tracking — timeline + ETA + token + invoice total.

    By design open-access (UUID is the security boundary) so the same URL
    works for Aria-booked guests who don't hold a JWT and for signed-in
    patients on the patient portal.
    """
    payload = await pharmacy_service.get_patient_tracking(db, fulfillment_id)
    if payload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return PatientTrackingResponse.model_validate(payload)


@router.post("/orders/{fulfillment_id}/validate", response_model=ValidationRunResponse)
async def order_validate(
    fulfillment_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ValidationRunResponse:
    """Re-run the 6-step validation pipeline on demand.

    The queue endpoint already triggers validation on first sighting;
    this route is for the "Re-validate" button on the dispense screen
    (e.g. after the doctor edits the Rx upstream).
    """
    try:
        payload = await pharmacy_service.run_validation(db, fulfillment_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return ValidationRunResponse.model_validate(payload)


@router.post(
    "/orders/emergency",
    response_model=OrderDetail,
    status_code=status.HTTP_201_CREATED,
)
async def emergency_order_create(
    body: EmergencyOrderRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> OrderDetail:
    """Create a P1 emergency fast-track order — fires the red banner."""
    try:
        payload = await pharmacy_service.create_emergency_order(
            db,
            patient_id=body.patient_id,
            hospital_id=body.hospital_id,
            items=[it.model_dump() for it in body.items],
            note=body.note,
            raised_by=user.user_id if user else None,
            doctor_id=body.doctor_id,
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return OrderDetail.model_validate(payload)


@router.get("/counters")
async def list_counters(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """List active pharmacy counters — used by the counter-display page (B3)."""
    return await pharmacy_service.list_counters(db, hospital_id)


@router.get("/lookup/patients")
async def lookup_patients(
    q: str | None = Query(None, max_length=80),
    limit: int = Query(12, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Patient picker for the emergency-order modal."""
    return await pharmacy_service.lookup_patients(db, q=q, limit=limit)


@router.get("/lookup/drugs")
async def lookup_drugs(
    q: str | None = Query(None, max_length=80),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Drug picker for the emergency-order modal."""
    return await pharmacy_service.lookup_drugs(db, q=q, limit=limit)


# ── B4 — Inventory dashboard (F6) ────────────────────────────────────────


@router.get("/inventory/summary", response_model=InventorySummary)
async def inventory_summary(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> InventorySummary:
    """4-card summary for the inventory dashboard top strip."""
    payload = await pharmacy_service.get_inventory_summary(db, hospital_id)
    return InventorySummary.model_validate(payload)


@router.get("/inventory/alerts", response_model=list[InventoryAlert])
async def inventory_alerts(
    hospital_id: UUID | None = Query(None),
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[InventoryAlert]:
    """Actionable alert feed (low-stock + near-expiry + OOS)."""
    rows = await pharmacy_service.get_inventory_alerts(db, hospital_id, limit=limit)
    return [InventoryAlert.model_validate(r) for r in rows]


@router.get("/inventory/search", response_model=list[InventoryRow])
async def inventory_search(
    q: str | None = Query(None, max_length=80),
    hospital_id: UUID | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[InventoryRow]:
    """Stock search table — drug + available/reserved/earliest expiry/status."""
    rows = await pharmacy_service.search_inventory(
        db, q=q, hospital_id=hospital_id, limit=limit
    )
    return [InventoryRow.model_validate(r) for r in rows]


# ── B4 — Purchase requests (F6 action) ───────────────────────────────────


@router.post(
    "/purchase-requests",
    response_model=PurchaseRequestDetail,
    status_code=status.HTTP_201_CREATED,
)
async def purchase_request_create(
    body: PurchaseRequestCreate,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> PurchaseRequestDetail:
    """Raise a PR for a drug — trigger inferred from current stock state."""
    # raised_by is mandatory in the service. Without a token we fall back
    # to a NIL UUID — fine for the demo; production should require auth.
    raised_by = user.user_id if user else UUID("00000000-0000-0000-0000-000000000000")
    try:
        payload = await pharmacy_service.create_purchase_request(
            db,
            drug_id=body.drug_id,
            hospital_id=body.hospital_id,
            quantity_requested=body.quantity_requested,
            reason=body.reason,
            raised_by=raised_by,
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PurchaseRequestDetail.model_validate(payload)


@router.get("/purchase-requests", response_model=list[PurchaseRequestDetail])
async def purchase_request_list(
    hospital_id: UUID | None = Query(None),
    pr_status: str | None = Query(None, alias="status", max_length=20),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[PurchaseRequestDetail]:
    """List PRs (optionally filtered by hospital + status)."""
    rows = await pharmacy_service.list_purchase_requests(
        db, hospital_id=hospital_id, status_filter=pr_status, limit=limit,
    )
    return [PurchaseRequestDetail.model_validate(r) for r in rows]


# ── B4 — Substitution workflow (F8) ──────────────────────────────────────


@router.get(
    "/orders/{fulfillment_id}/substitutions/suggest",
    response_model=list[SubstitutionSuggestion],
)
async def substitution_suggest(
    fulfillment_id: UUID,
    drug_id: UUID = Query(...),
    required_qty: int = Query(1, ge=1),
    db: AsyncSession = Depends(get_db),
) -> list[SubstitutionSuggestion]:
    """Suggest substitutes for one drug on this order, ranked by similarity.

    The fulfillment_id is in the URL so future RBAC checks can scope
    substitution suggestions to a specific in-flight order, and so the
    service can use the order's hospital_id to filter inventory.
    """
    detail = await pharmacy_service.get_order_detail(db, fulfillment_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    rows = await pharmacy_service.find_substitutes(
        db,
        drug_id=drug_id,
        hospital_id=detail["hospital_id"],
        required_qty=required_qty,
    )
    return [SubstitutionSuggestion.model_validate(r) for r in rows]


@router.post(
    "/orders/{fulfillment_id}/substitutions",
    response_model=SubstitutionDetail,
    status_code=status.HTTP_201_CREATED,
)
async def substitution_propose(
    fulfillment_id: UUID,
    body: ProposeSubstitutionRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> SubstitutionDetail:
    """Propose a substitute. Generic subs go straight to ``proposed``;
    therapeutic subs land in ``pending_doctor`` for doctor review."""
    proposed_by = user.user_id if user else UUID("00000000-0000-0000-0000-000000000000")
    try:
        payload = await pharmacy_service.propose_substitution(
            db,
            fulfillment_id=fulfillment_id,
            prescription_item_id=body.prescription_item_id,
            substitute_drug_id=body.substitute_drug_id,
            reason=body.reason,
            proposed_by=proposed_by,
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return SubstitutionDetail.model_validate(payload)


@router.post(
    "/substitutions/{substitution_id}/approve",
    response_model=SubstitutionDetail,
)
async def substitution_approve(
    substitution_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> SubstitutionDetail:
    """Approve a substitution. Generic subs swap the dispense pick."""
    try:
        payload = await pharmacy_service.review_substitution(
            db,
            substitution_id=substitution_id,
            approve=True,
            reviewer_id=user.user_id if user else None,
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return SubstitutionDetail.model_validate(payload)


@router.post(
    "/substitutions/{substitution_id}/reject",
    response_model=SubstitutionDetail,
)
async def substitution_reject(
    substitution_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> SubstitutionDetail:
    """Reject a proposed substitution."""
    try:
        payload = await pharmacy_service.review_substitution(
            db,
            substitution_id=substitution_id,
            approve=False,
            reviewer_id=user.user_id if user else None,
        )
    except pharmacy_service.PharmacyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return SubstitutionDetail.model_validate(payload)


# ── B4 — Counter display (F9) ────────────────────────────────────────────


@router.get("/counter-display", response_model=CounterDisplayResponse)
async def counter_display(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> CounterDisplayResponse:
    """Public TV-screen counter display. No auth — UUID-by-URL access."""
    payload = await pharmacy_service.get_counter_display(db, hospital_id)
    return CounterDisplayResponse.model_validate(payload)


# ── B4 — Audit trail viewer (F10) ────────────────────────────────────────


@router.get("/audit", response_model=AuditLogPage)
async def audit_list(
    user_id: UUID | None = Query(None),
    entity_id: UUID | None = Query(None),
    action_prefix: str = Query("pharmacy.", max_length=40),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> AuditLogPage:
    """Paginated audit feed for pharmacy actions."""
    payload = await pharmacy_service.list_audit_log(
        db,
        action_prefix=action_prefix,
        user_id=user_id,
        entity_id=entity_id,
        page=page,
        size=size,
    )
    return AuditLogPage.model_validate(payload)

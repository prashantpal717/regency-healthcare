"""Lab & Pathology portal — staff operations endpoints (L1-B).

The order → collect → accession surface::

    GET   /api/lab/catalog                      — orderable tests / panels
    POST  /api/lab/orders                        — create an order
    GET   /api/lab/orders                         — list orders (worklist feed)
    GET   /api/lab/orders/{order_id}              — order detail
    POST  /api/lab/orders/{order_id}/collect      — collect a barcoded specimen
    POST  /api/lab/specimens/accession            — accession a specimen
    POST  /api/lab/specimens/{specimen_id}/reject — reject a specimen
    GET   /api/lab/discharge-clearances           — pending-discharge worklist filter (Phase 3)

Routers stay thin (routers/CLAUDE.md #1): they validate input, delegate to
:mod:`app.services.lab_order_service`, and map domain errors to HTTP
(``ValueError`` → 400, ``LookupError`` → 404). Auth uses
``get_optional_user`` so audit rows carry a user_id when a staff token is
present — matching the pharmacy / admin-portal convention of pairing open
backend endpoints with a frontend ``<AdminGuard>``.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_optional_user
from app.schemas.ipd import DischargeClearanceQueueItem
from app.schemas.lab import (
    AccessionRequest,
    AdjustReagentRequest,
    AnalyzerIngestRequest,
    AnalyzerIngestResponse,
    CollectSpecimenRequest,
    CreateOrderRequest,
    CreateReagentLotRequest,
    CreateHistopathRequest,
    EnterResultsRequest,
    HistopathCaseItem,
    HomeCollectionItem,
    HomeCollectionRequest,
    InterpretationDraft,
    LabAuditPage,
    LabDisplayBoard,
    LabMetrics,
    LabOrderDetail,
    LabOrderListItem,
    LabReportStaffDetail,
    LeveyJennings,
    PendingValidationItem,
    QcMaterialItem,
    QcRunResult,
    ReagentLotItem,
    RecordQcRunRequest,
    ReferItemRequest,
    RejectSpecimenRequest,
    ReportHistopathRequest,
    ResultEntryForm,
    SimulateRunRequest,
    TestCatalogItem,
    UpdateHistopathRequest,
    ValidateReportRequest,
)
from app.services import (
    ipd_discharge_service,
    lab_analyzer_service,
    lab_histopath_service,
    lab_order_service,
    lab_qc_service,
    lab_reagent_service,
    lab_result_service,
)

router = APIRouter(prefix="/api/lab", tags=["lab"])


# ── Catalogue ─────────────────────────────────────────────────────────────


@router.get("/metrics", response_model=LabMetrics)
async def lab_metrics(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> LabMetrics:
    """KPI roll-up for the worklist header + TAT panel (L2-D)."""
    payload = await lab_order_service.get_dashboard_metrics(db, hospital_id=hospital_id)
    return LabMetrics(**payload)


@router.get("/display", response_model=LabDisplayBoard)
async def lab_display(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> LabDisplayBoard:
    """Public waiting-area board — accession + panel only, no patient PII (L2-D)."""
    payload = await lab_order_service.get_display_board(db, hospital_id=hospital_id)
    return LabDisplayBoard(**payload)


@router.get("/discharge-clearances", response_model=list[DischargeClearanceQueueItem])
async def discharge_clearances(
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_optional_user),
) -> list[dict]:
    """Admissions with pending results blocking discharge — the "pending
    results for discharging patients" worklist filter (doc §3.1)."""
    return await ipd_discharge_service.list_pending_clearances(db, clearance_type="lab")


@router.get("/catalog", response_model=list[TestCatalogItem])
async def list_catalog(
    department: str | None = Query(None),
    q: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[TestCatalogItem]:
    """Browse orderable tests/panels for the doctor order widget."""
    rows = await lab_order_service.list_catalog(db, department=department, q=q)
    return [TestCatalogItem(**r) for r in rows]


# ── Orders ────────────────────────────────────────────────────────────────


@router.post("/orders", response_model=LabOrderDetail, status_code=status.HTTP_201_CREATED)
async def create_order(
    body: CreateOrderRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabOrderDetail:
    """Create a lab order with one item per ordered test."""
    try:
        payload = await lab_order_service.create_order(
            db,
            patient_id=body.patient_id,
            test_ids=body.test_ids,
            priority=body.priority,
            ordered_by=body.ordered_by,
            encounter_id=body.encounter_id,
            hospital_id=body.hospital_id,
            account_id=body.account_id,
            clinical_notes=body.clinical_notes,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LabOrderDetail(**payload)


@router.get("/orders", response_model=list[LabOrderListItem])
async def list_orders(
    hospital_id: UUID | None = Query(None),
    order_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[LabOrderListItem]:
    """List orders (newest first) for the worklist / collection screens."""
    rows = await lab_order_service.list_orders(
        db, hospital_id=hospital_id, order_status=order_status, page=page, size=size
    )
    return [LabOrderListItem(**r) for r in rows]


@router.get("/orders/{order_id}", response_model=LabOrderDetail)
async def get_order(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> LabOrderDetail:
    """Full order detail — patient, items, specimens."""
    payload = await lab_order_service.get_order_detail(db, order_id)
    if payload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lab order not found")
    return LabOrderDetail(**payload)


@router.post("/orders/{order_id}/collect", response_model=LabOrderDetail)
async def collect_specimen(
    order_id: UUID,
    body: CollectSpecimenRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabOrderDetail:
    """Draw + barcode a specimen; advance the order to collected."""
    try:
        payload = await lab_order_service.collect_specimen(
            db,
            order_id=order_id,
            barcode=body.barcode,
            container_type=body.container_type,
            collection_site=body.collection_site,
            fasting_confirmed=body.fasting_confirmed,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LabOrderDetail(**payload)


# ── Home collection + referral (L3-C) ──────────────────────────────────────


@router.get("/home-collections", response_model=list[HomeCollectionItem])
async def home_collections(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[HomeCollectionItem]:
    """Pending home-collection orders for the phlebotomy worklist."""
    rows = await lab_order_service.list_home_collections(db, hospital_id=hospital_id)
    return [HomeCollectionItem(**r) for r in rows]


@router.post("/orders/{order_id}/home-collection", response_model=LabOrderDetail)
async def schedule_home_collection(
    order_id: UUID,
    body: HomeCollectionRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabOrderDetail:
    """Flag an order for home collection (address + optional slot)."""
    try:
        payload = await lab_order_service.schedule_home_collection(
            db,
            order_id=order_id,
            home_address=body.home_address,
            scheduled_at=body.scheduled_at,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LabOrderDetail(**payload)


@router.post("/order-items/{order_item_id}/refer", response_model=LabOrderDetail)
async def refer_item(
    order_item_id: UUID,
    body: ReferItemRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabOrderDetail:
    """Mark a test as a send-out to an external/referral lab."""
    try:
        payload = await lab_order_service.refer_item(
            db,
            order_item_id=order_item_id,
            external_lab=body.external_lab,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LabOrderDetail(**payload)


# ── Specimens ─────────────────────────────────────────────────────────────


@router.post("/specimens/accession", response_model=LabOrderDetail)
async def accession_specimen(
    body: AccessionRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabOrderDetail:
    """Receive a collected specimen; assign a durable accession number."""
    try:
        payload = await lab_order_service.accession_specimen(
            db,
            barcode=body.barcode,
            specimen_id=body.specimen_id,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LabOrderDetail(**payload)


@router.post("/specimens/{specimen_id}/reject", response_model=LabOrderDetail)
async def reject_specimen(
    specimen_id: UUID,
    body: RejectSpecimenRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabOrderDetail:
    """Reject a specimen and flag its order items for recollection."""
    try:
        payload = await lab_order_service.reject_specimen(
            db,
            specimen_id=specimen_id,
            reason=body.reason,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LabOrderDetail(**payload)


# ── Result entry + validation (L1-C) ──────────────────────────────────────


@router.get("/order-items/{order_item_id}/result-form", response_model=ResultEntryForm)
async def result_entry_form(
    order_item_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ResultEntryForm:
    """Analytes to capture for an order item (range-resolved for the patient)."""
    try:
        payload = await lab_result_service.get_result_entry_form(db, order_item_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return ResultEntryForm(**payload)


@router.post("/order-items/{order_item_id}/results", response_model=LabReportStaffDetail)
async def enter_results(
    order_item_id: UUID,
    body: EnterResultsRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabReportStaffDetail:
    """Capture + flag results; create a report awaiting pathologist sign-out."""
    try:
        payload = await lab_result_service.enter_results(
            db,
            order_item_id=order_item_id,
            results=[r.model_dump() for r in body.results],
            report_date=body.report_date,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LabReportStaffDetail(**payload)


@router.get("/validations", response_model=list[PendingValidationItem])
async def pending_validations(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[PendingValidationItem]:
    """The pathologist sign-out queue."""
    rows = await lab_result_service.get_pending_validations(db, hospital_id=hospital_id)
    return [PendingValidationItem(**r) for r in rows]


@router.get("/reports/{report_id}/validation", response_model=LabReportStaffDetail)
async def report_for_validation(
    report_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> LabReportStaffDetail:
    """Validation-canvas detail for one report."""
    payload = await lab_result_service.get_report_for_validation(db, report_id)
    if payload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lab report not found")
    return LabReportStaffDetail(**payload)


@router.post("/reports/{report_id}/validate", response_model=LabReportStaffDetail | None)
async def validate_report(
    report_id: UUID,
    body: ValidateReportRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabReportStaffDetail | None:
    """Pathologist HITL gate: accept (release + charge + notify) or reject."""
    try:
        payload = await lab_result_service.validate_report(
            db,
            report_id=report_id,
            action=body.action,
            validated_by=body.validated_by,
            summary_en=body.summary_en,
            summary_hi=body.summary_hi,
            reason=body.reason,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    # `reject` discards the report and returns null.
    return LabReportStaffDetail(**payload) if payload else None


@router.post("/reports/{report_id}/autoverify", response_model=LabReportStaffDetail | None)
async def autoverify_report(
    report_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> LabReportStaffDetail | None:
    """Run the autoverification rules (L2-B): release if clean, else hold."""
    try:
        payload = await lab_result_service.autoverify_report(
            db, report_id=report_id, user_id=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    # None → held for a human (abnormal / critical / delta breach).
    return LabReportStaffDetail(**payload) if payload else None


@router.post("/reports/{report_id}/interpret", response_model=InterpretationDraft)
async def interpret_report(
    report_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> InterpretationDraft:
    """Generate an AI-assisted interpretation draft (L2-C, HITL — not saved).

    Rule-based floor + best-effort LLM enrichment; the model is never on the
    critical path. The pathologist edits/accepts it at sign-out.
    """
    try:
        payload = await lab_result_service.generate_interpretation(db, report_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return InterpretationDraft(**payload)


# ── Analyzer ingest + simulation (L2-A/B) ──────────────────────────────────


@router.post("/analyzer/ingest", response_model=AnalyzerIngestResponse)
async def analyzer_ingest(
    body: AnalyzerIngestRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> AnalyzerIngestResponse:
    """Ingest one analyzer message (HL7/ASTM/manual) and populate results."""
    try:
        payload = await lab_analyzer_service.ingest(
            db,
            barcode=body.barcode,
            protocol=body.protocol,
            raw=body.raw,
            readings=[r.model_dump() for r in body.readings] if body.readings else None,
            analyzer_name=body.analyzer_name,
            autoverify=body.autoverify,
            user_id=user.user_id if user else None,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return AnalyzerIngestResponse(**payload)


@router.post("/orders/{order_id}/simulate", response_model=AnalyzerIngestResponse)
async def simulate_order(
    order_id: UUID,
    body: SimulateRunRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> AnalyzerIngestResponse:
    """Run the offline analyzer simulator over an accessioned order (demo/QA)."""
    try:
        payload = await lab_analyzer_service.simulate_order(
            db,
            order_id=order_id,
            mode=body.mode,
            autoverify=body.autoverify,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return AnalyzerIngestResponse(**payload)


# ── Quality control (L3-A) ─────────────────────────────────────────────────


@router.get("/qc/materials", response_model=list[QcMaterialItem])
async def qc_materials(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[QcMaterialItem]:
    """Active control materials with their latest QC status."""
    rows = await lab_qc_service.list_materials(db, hospital_id=hospital_id)
    return [QcMaterialItem(**r) for r in rows]


@router.post("/qc/runs", response_model=QcRunResult)
async def qc_record_run(
    body: RecordQcRunRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> QcRunResult:
    """Record a control measurement; compute z-score + Westgard outcome."""
    try:
        payload = await lab_qc_service.record_run(
            db,
            material_id=body.material_id,
            measured_value=body.measured_value,
            run_by=user.user_id if user else None,
            comment=body.comment,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return QcRunResult(**payload)


@router.get("/qc/materials/{material_id}/chart", response_model=LeveyJennings)
async def qc_chart(
    material_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> LeveyJennings:
    """Levey-Jennings chart payload (target mean + SD bands + run series)."""
    try:
        payload = await lab_qc_service.levey_jennings(db, material_id=material_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return LeveyJennings(**payload)


# ── Reagent lots (L3-B) ────────────────────────────────────────────────────


@router.get("/reagents", response_model=list[ReagentLotItem])
async def reagent_lots(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[ReagentLotItem]:
    """Reagent lots with derived status (ok / low / near_expiry / expired)."""
    rows = await lab_reagent_service.list_lots(db, hospital_id=hospital_id)
    return [ReagentLotItem(**r) for r in rows]


@router.post("/reagents", response_model=ReagentLotItem, status_code=status.HTTP_201_CREATED)
async def reagent_create(
    body: CreateReagentLotRequest,
    db: AsyncSession = Depends(get_db),
) -> ReagentLotItem:
    """Add a received reagent lot."""
    try:
        payload = await lab_reagent_service.create_lot(
            db,
            name=body.name,
            lot_number=body.lot_number,
            test_id=body.test_id,
            vendor=body.vendor,
            unit=body.unit,
            quantity_on_hand=body.quantity_on_hand,
            reorder_level=body.reorder_level,
            received_date=body.received_date,
            expiry_date=body.expiry_date,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ReagentLotItem(**payload)


@router.post("/reagents/{lot_id}/adjust", response_model=ReagentLotItem)
async def reagent_adjust(
    lot_id: UUID,
    body: AdjustReagentRequest,
    db: AsyncSession = Depends(get_db),
) -> ReagentLotItem:
    """Increment/decrement a lot's on-hand quantity."""
    try:
        payload = await lab_reagent_service.adjust_quantity(db, lot_id=lot_id, delta=body.delta)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return ReagentLotItem(**payload)


# ── Histopathology / cytology (L3-E) ───────────────────────────────────────


@router.get("/histopath", response_model=list[HistopathCaseItem])
async def histopath_list(
    hospital_id: UUID | None = Query(None),
    case_status: str | None = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> list[HistopathCaseItem]:
    """List anatomic-pathology cases (newest first)."""
    rows = await lab_histopath_service.list_cases(db, hospital_id=hospital_id, case_status=case_status)
    return [HistopathCaseItem(**r) for r in rows]


@router.post("/histopath", response_model=HistopathCaseItem, status_code=status.HTTP_201_CREATED)
async def histopath_create(
    body: CreateHistopathRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> HistopathCaseItem:
    """Register a histopathology / cytology case."""
    try:
        payload = await lab_histopath_service.create_case(
            db,
            patient_id=body.patient_id,
            specimen_type=body.specimen_type,
            clinical_history=body.clinical_history,
            order_id=body.order_id,
            hospital_id=body.hospital_id,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return HistopathCaseItem(**payload)


@router.get("/histopath/{case_id}", response_model=HistopathCaseItem)
async def histopath_get(
    case_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> HistopathCaseItem:
    """One case detail."""
    payload = await lab_histopath_service.get_case(db, case_id)
    if payload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Histopathology case not found")
    return HistopathCaseItem(**payload)


@router.patch("/histopath/{case_id}", response_model=HistopathCaseItem)
async def histopath_update(
    case_id: UUID,
    body: UpdateHistopathRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> HistopathCaseItem:
    """Save gross / microscopic / diagnosis text and/or advance status."""
    try:
        payload = await lab_histopath_service.update_case(
            db,
            case_id=case_id,
            gross_description=body.gross_description,
            microscopic_description=body.microscopic_description,
            diagnosis=body.diagnosis,
            status=body.status,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return HistopathCaseItem(**payload)


@router.post("/histopath/{case_id}/report", response_model=HistopathCaseItem)
async def histopath_report(
    case_id: UUID,
    body: ReportHistopathRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> HistopathCaseItem:
    """Sign out a case (requires a diagnosis); notifies the patient."""
    try:
        payload = await lab_histopath_service.report_case(
            db,
            case_id=case_id,
            pathologist_id=body.pathologist_id,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return HistopathCaseItem(**payload)


# ── Audit (L1-E) ───────────────────────────────────────────────────────────


@router.get("/audit", response_model=LabAuditPage)
async def audit_list(
    user_id: UUID | None = Query(None),
    entity_id: UUID | None = Query(None),
    action_prefix: str = Query("lab.", max_length=40),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> LabAuditPage:
    """Paginated audit feed for lab actions (order / specimen / report)."""
    payload = await lab_order_service.list_audit_log(
        db,
        action_prefix=action_prefix,
        user_id=user_id,
        entity_id=entity_id,
        page=page,
        size=size,
    )
    return LabAuditPage.model_validate(payload)

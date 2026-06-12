"""Blood Bank portal — staff operations endpoints (Phase 1).

The donor → donation → separate → screen → release → inventory surface::

    # Dashboard
    GET   /api/blood-bank/metrics                          — KPI roll-up + stock grid

    # Donors
    POST  /api/blood-bank/donors                           — register a donor
    GET   /api/blood-bank/donors                           — search the registry
    GET   /api/blood-bank/donors/{donor_id}                — donor detail + eligibility
    PATCH /api/blood-bank/donors/{donor_id}                — update profile
    POST  /api/blood-bank/donors/{donor_id}/defer          — defer / reinstate

    # Donations + components
    POST  /api/blood-bank/donations                        — record a collection
    GET   /api/blood-bank/donations                        — list donations
    GET   /api/blood-bank/donations/{donation_id}          — donation detail
    POST  /api/blood-bank/donations/{donation_id}/separate — split into units

    # Screening (self-contained typing + TTI, HITL release gate)
    POST  /api/blood-bank/donations/{donation_id}/screening        — enter results
    POST  /api/blood-bank/donations/{donation_id}/screening/review — accept/reject

    # Inventory
    GET   /api/blood-bank/units                            — FEFO unit list
    POST  /api/blood-bank/units/{unit_id}/discard          — wastage off-ramp

Routers stay thin (routers/CLAUDE.md #1): validate input, delegate to
``blood_donor_service`` / ``blood_inventory_service``, map domain errors to
HTTP (``ValueError`` → 400, ``LookupError`` → 404). Auth uses
``get_optional_user`` so audit rows carry a user_id when a staff token is
present — matching the lab / pharmacy convention of pairing open backend
endpoints with the frontend ``<AdminGuard>``. RBAC (technician vs officer) is
enforced by the portal shell guard.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_active_patient_id, get_optional_user
from app.schemas.blood_bank import (
    AlertsResponse,
    AnalyticsResponse,
    BloodBankMetrics,
    CampCreate,
    CampItem,
    CampStatusUpdate,
    DonationCreate,
    DonationDetail,
    DonationListItem,
    DonorCreate,
    DonorDeferRequest,
    DonorDetail,
    DonorEligibility,
    DonorListItem,
    DonorUpdate,
    EnterCrossmatchRequest,
    PatientBloodRequest,
    PatientDonorCard,
    PublicAvailabilityCell,
    ReactionReportRequest,
    RequestCreate,
    RequestDetail,
    RequestListItem,
    ReserveResponse,
    ReviewActionRequest,
    ScreeningDetail,
    ScreeningResultEntry,
    ScreeningReviewRequest,
    SeparateRequest,
    TransfusionActionRequest,
    UnitDiscardRequest,
    UnitListItem,
)
from app.services import (
    blood_analytics_service,
    blood_camp_service,
    blood_donor_service,
    blood_inventory_service,
    blood_request_service,
)

router = APIRouter(prefix="/api/blood-bank", tags=["blood-bank"])


# ── Dashboard ─────────────────────────────────────────────────────────────────


@router.get("/metrics", response_model=BloodBankMetrics)
async def blood_bank_metrics(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> BloodBankMetrics:
    """KPI roll-up + (component × group) stock grid for the dashboard header."""
    payload = await blood_inventory_service.get_metrics(db, hospital_id=hospital_id)
    return BloodBankMetrics(**payload)


# ── Donors ────────────────────────────────────────────────────────────────────


@router.post("/donors", response_model=DonorDetail, status_code=status.HTTP_201_CREATED)
async def register_donor(
    body: DonorCreate,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> DonorDetail:
    """Register a new blood donor (captures DPDP consent + policy version)."""
    donor = await blood_donor_service.register_donor(
        db, data=body.model_dump(), user_id=user.user_id if user else None
    )
    return _donor_detail(donor)


@router.get("/donors", response_model=list[DonorListItem])
async def list_donors(
    q: str | None = Query(None),
    blood_group: str | None = Query(None),
    donor_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[DonorListItem]:
    """Search the donor registry (newest first)."""
    rows = await blood_donor_service.list_donors(
        db, q=q, blood_group=blood_group, status=donor_status, page=page, size=size
    )
    return [DonorListItem.model_validate(r) for r in rows]


@router.get("/donors/{donor_id}", response_model=DonorDetail)
async def get_donor(
    donor_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> DonorDetail:
    """Donor profile with a computed eligibility verdict."""
    try:
        donor = await blood_donor_service.get_donor(db, donor_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return _donor_detail(donor)


@router.patch("/donors/{donor_id}", response_model=DonorDetail)
async def update_donor(
    donor_id: UUID,
    body: DonorUpdate,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> DonorDetail:
    """Patch a donor profile (only provided fields are written)."""
    try:
        donor = await blood_donor_service.update_donor(
            db, donor_id=donor_id, data=body.model_dump(exclude_unset=True),
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return _donor_detail(donor)


@router.post("/donors/{donor_id}/defer", response_model=DonorDetail)
async def defer_donor(
    donor_id: UUID,
    body: DonorDeferRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> DonorDetail:
    """Defer or reinstate a donor (NABH donor-deferral register)."""
    try:
        donor = await blood_donor_service.set_deferral(
            db,
            donor_id=donor_id,
            action=body.action,
            deferral_type=body.deferral_type,
            reason=body.reason,
            deferred_until=body.deferred_until,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _donor_detail(donor)


# ── Donations + component separation ──────────────────────────────────────────


@router.post("/donations", response_model=DonationDetail, status_code=status.HTTP_201_CREATED)
async def record_donation(
    body: DonationCreate,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> DonationDetail:
    """Record a whole-blood collection (re-checks donor eligibility)."""
    try:
        donation = await blood_inventory_service.record_donation(
            db, data=body.model_dump(), user_id=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_inventory_service.get_donation_detail(db, donation.id)
    return DonationDetail(**payload)


@router.get("/donations", response_model=list[DonationListItem])
async def list_donations(
    hospital_id: UUID | None = Query(None),
    donation_status: str | None = Query(None, alias="status"),
    screening_status: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[DonationListItem]:
    """List donations (newest first) with screening roll-up + unit counts."""
    rows = await blood_inventory_service.list_donations(
        db,
        hospital_id=hospital_id,
        status=donation_status,
        screening_status=screening_status,
        page=page,
        size=size,
    )
    return [DonationListItem(**r) for r in rows]


@router.get("/donations/{donation_id}", response_model=DonationDetail)
async def get_donation(
    donation_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> DonationDetail:
    """Full donation view — donor info, screening, and component units."""
    try:
        payload = await blood_inventory_service.get_donation_detail(db, donation_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return DonationDetail(**payload)


@router.post("/donations/{donation_id}/separate", response_model=DonationDetail)
async def separate_donation(
    donation_id: UUID,
    body: SeparateRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> DonationDetail:
    """Split a collected donation into 1..N quarantined component units."""
    try:
        await blood_inventory_service.separate_units(
            db,
            donation_id=donation_id,
            components=[c.model_dump() for c in body.components],
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_inventory_service.get_donation_detail(db, donation_id)
    return DonationDetail(**payload)


# ── Screening (HITL release gate) ─────────────────────────────────────────────


@router.post("/donations/{donation_id}/screening", response_model=ScreeningDetail)
async def enter_screening(
    donation_id: UUID,
    body: ScreeningResultEntry,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> ScreeningDetail:
    """Enter confirmatory ABO + the five TTI markers (awaits officer review)."""
    try:
        screening = await blood_inventory_service.enter_screening(
            db, donation_id=donation_id, data=body.model_dump(),
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ScreeningDetail.model_validate(screening)


@router.post(
    "/donations/{donation_id}/screening/review", response_model=ScreeningDetail
)
async def review_screening(
    donation_id: UUID,
    body: ScreeningReviewRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> ScreeningDetail:
    """HITL gate: accept (release units to stock) or reject (discard all).

    A reactive TTI marker can never be accepted — units must be discarded. This
    mirrors the lab's pathologist sign-out gate; no unit is auto-released.
    """
    try:
        screening = await blood_inventory_service.review_screening(
            db,
            donation_id=donation_id,
            action=body.action,
            remarks=body.remarks,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ScreeningDetail.model_validate(screening)


# ── Inventory ─────────────────────────────────────────────────────────────────


@router.get("/units", response_model=list[UnitListItem])
async def list_units(
    hospital_id: UUID | None = Query(None),
    component_type: str | None = Query(None),
    blood_group: str | None = Query(None),
    unit_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[UnitListItem]:
    """List blood units, FEFO-ordered (nearest expiry first)."""
    rows = await blood_inventory_service.list_units(
        db,
        hospital_id=hospital_id,
        component_type=component_type,
        blood_group=blood_group,
        status=unit_status,
        page=page,
        size=size,
    )
    return [UnitListItem(**r) for r in rows]


@router.post("/units/{unit_id}/discard", response_model=UnitListItem)
async def discard_unit(
    unit_id: UUID,
    body: UnitDiscardRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> UnitListItem:
    """Discard a single unit (wastage / damage). Issued units can't be discarded."""
    try:
        payload = await blood_inventory_service.discard_unit(
            db, unit_id=unit_id, reason=body.reason,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return UnitListItem(**payload)


# ── Requests (Phase 2 — clinical transfusion loop) ────────────────────────────


@router.post("/requests", response_model=RequestDetail, status_code=status.HTTP_201_CREATED)
async def create_request(
    body: RequestCreate,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RequestDetail:
    """Raise a clinical blood request for a recipient patient."""
    try:
        request = await blood_request_service.create_request(
            db, data=body.model_dump(), user_id=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_request_service.get_request_detail(db, request.id)
    return RequestDetail(**payload)


@router.get("/requests", response_model=list[RequestListItem])
async def list_requests(
    hospital_id: UUID | None = Query(None),
    request_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[RequestListItem]:
    """List blood requests (newest first) with recipient name + status."""
    rows = await blood_request_service.list_requests(
        db, hospital_id=hospital_id, status=request_status, page=page, size=size
    )
    return [RequestListItem(**r) for r in rows]


@router.get("/requests/{request_id}", response_model=RequestDetail)
async def get_request(request_id: UUID, db: AsyncSession = Depends(get_db)) -> RequestDetail:
    """Full request view — recipient, crossmatches, and transfusions."""
    try:
        payload = await blood_request_service.get_request_detail(db, request_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return RequestDetail(**payload)


@router.post("/requests/{request_id}/reserve", response_model=ReserveResponse)
async def reserve_units(
    request_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> ReserveResponse:
    """Auto-reserve FEFO, ABO/Rh-compatible available units for the request."""
    try:
        payload = await blood_request_service.reserve_units(
            db, request_id=request_id, user_id=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ReserveResponse(**payload)


@router.post("/crossmatch/{crossmatch_id}/enter", response_model=RequestDetail)
async def enter_crossmatch(
    crossmatch_id: UUID,
    body: EnterCrossmatchRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RequestDetail:
    """Technician records the crossmatch method + result (awaits officer review)."""
    try:
        xm = await blood_request_service.enter_crossmatch(
            db, crossmatch_id=crossmatch_id, method=body.method, result=body.result,
            remarks=body.remarks, user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_request_service.get_request_detail(db, xm.request_id)
    return RequestDetail(**payload)


@router.post("/crossmatch/{crossmatch_id}/review", response_model=RequestDetail)
async def review_crossmatch(
    crossmatch_id: UUID,
    body: ReviewActionRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RequestDetail:
    """Officer HITL gate: accept a compatible crossmatch or reject (release unit)."""
    try:
        xm = await blood_request_service.review_crossmatch(
            db, crossmatch_id=crossmatch_id, action=body.action,
            remarks=body.remarks, user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_request_service.get_request_detail(db, xm.request_id)
    return RequestDetail(**payload)


@router.post("/crossmatch/{crossmatch_id}/issue", response_model=RequestDetail)
async def issue_unit(
    crossmatch_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RequestDetail:
    """Issue a crossmatch-cleared unit: open a transfusion + post the charge."""
    try:
        txn = await blood_request_service.issue_unit(
            db, crossmatch_id=crossmatch_id, user_id=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_request_service.get_request_detail(db, txn.request_id)
    return RequestDetail(**payload)


@router.post("/transfusions/{transfusion_id}/action", response_model=RequestDetail)
async def transfusion_action(
    transfusion_id: UUID,
    body: TransfusionActionRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RequestDetail:
    """Advance a bedside transfusion: start | complete | stop."""
    try:
        txn = await blood_request_service.update_transfusion(
            db, transfusion_id=transfusion_id, action=body.action,
            user_id=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_request_service.get_request_detail(db, txn.request_id)
    return RequestDetail(**payload)


@router.post("/transfusions/{transfusion_id}/reaction", response_model=RequestDetail)
async def report_reaction(
    transfusion_id: UUID,
    body: ReactionReportRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RequestDetail:
    """Record a transfusion adverse reaction (haemovigilance) — halts the transfusion."""
    try:
        await blood_request_service.report_reaction(
            db,
            transfusion_id=transfusion_id,
            reaction_type=body.reaction_type,
            severity=body.severity,
            symptoms=body.symptoms,
            action_taken=body.action_taken,
            user_id=user.user_id if user else None,
        )
        request_id = await blood_request_service.request_id_for_transfusion(db, transfusion_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    payload = await blood_request_service.get_request_detail(db, request_id)
    return RequestDetail(**payload)


# ── Analytics, alerts & compliance exports (Phase 3) ──────────────────────────


@router.get("/analytics", response_model=AnalyticsResponse)
async def analytics(
    hospital_id: UUID | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
) -> AnalyticsResponse:
    """Collection-vs-demand, wastage, TAT, retention, and distribution roll-up."""
    payload = await blood_analytics_service.get_analytics(db, hospital_id=hospital_id, days=days)
    return AnalyticsResponse(**payload)


@router.get("/alerts", response_model=AlertsResponse)
async def alerts(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> AlertsResponse:
    """Operational alerts: low stock by group, expiring units, recall donors."""
    payload = await blood_analytics_service.get_alerts(db, hospital_id=hospital_id)
    return AlertsResponse(**payload)


@router.get("/export/{report}")
async def export_register(report: str, db: AsyncSession = Depends(get_db)) -> Response:
    """eRaktKosh/NABH-aligned CSV register: ``donors`` | ``stock`` | ``issues``."""
    fn = blood_analytics_service.EXPORTS.get(report)
    if fn is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown report")
    csv_text = await fn(db)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="blood_bank_{report}.csv"'},
    )


# ── Public surface (Phase 3b — unauthenticated, no PII) ───────────────────────


@router.get("/public/availability", response_model=list[PublicAvailabilityCell])
async def public_availability(
    hospital_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[PublicAvailabilityCell]:
    """Public blood-availability widget — group-wise counts + status, no PII."""
    rows = await blood_analytics_service.get_public_availability(db, hospital_id=hospital_id)
    return [PublicAvailabilityCell(**r) for r in rows]


# ── Patient-facing reads (Phase 3b — caregiver-aware) ─────────────────────────


@router.get("/me/card", response_model=PatientDonorCard)
async def my_donor_card(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> PatientDonorCard:
    """The signed-in patient's donor card (caregiver context via X-Acting-For)."""
    payload = await blood_donor_service.get_patient_donor_card(db, patient_id)
    return PatientDonorCard(**payload)


@router.get("/me/requests", response_model=list[PatientBloodRequest])
async def my_blood_requests(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> list[PatientBloodRequest]:
    """Blood requests raised for the signed-in patient, with issue progress."""
    rows = await blood_request_service.list_patient_requests(db, patient_id)
    return [PatientBloodRequest(**r) for r in rows]


# ── Donation camps (Phase 3b) ─────────────────────────────────────────────────


@router.post("/camps", response_model=CampItem, status_code=status.HTTP_201_CREATED)
async def create_camp(
    body: CampCreate,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> CampItem:
    """Schedule a new blood-donation camp."""
    camp = await blood_camp_service.create_camp(
        db, data=body.model_dump(), user_id=user.user_id if user else None
    )
    payload = await blood_camp_service.get_camp(db, camp.id)
    return CampItem(**payload)


@router.get("/camps", response_model=list[CampItem])
async def list_camps(
    hospital_id: UUID | None = Query(None),
    camp_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[CampItem]:
    """List camps (soonest first) with aggregated donation/unit stats."""
    rows = await blood_camp_service.list_camps(
        db, hospital_id=hospital_id, status=camp_status, page=page, size=size
    )
    return [CampItem(**r) for r in rows]


@router.get("/camps/{camp_id}", response_model=CampItem)
async def get_camp(camp_id: UUID, db: AsyncSession = Depends(get_db)) -> CampItem:
    """Camp detail with aggregated stats."""
    try:
        payload = await blood_camp_service.get_camp(db, camp_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CampItem(**payload)


@router.patch("/camps/{camp_id}/status", response_model=CampItem)
async def update_camp_status(
    camp_id: UUID,
    body: CampStatusUpdate,
    db: AsyncSession = Depends(get_db),
    user: Optional[CurrentUser] = Depends(get_optional_user),
) -> CampItem:
    """Transition a camp's status (planned → active → completed / cancelled)."""
    try:
        payload = await blood_camp_service.update_camp_status(
            db, camp_id=camp_id, status=body.status, user_id=user.user_id if user else None
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CampItem(**payload)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _donor_detail(donor: object) -> DonorDetail:
    """Build a DonorDetail response, attaching the computed eligibility verdict."""
    detail = DonorDetail.model_validate(donor)
    verdict = blood_donor_service.compute_eligibility(donor)  # type: ignore[arg-type]
    detail.eligibility = DonorEligibility(**verdict)
    return detail

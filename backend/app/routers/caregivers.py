"""Caregiver portal endpoints — `/api/caregiver/*`.

Thin router. Logic lives in :mod:`app.services.caregiver_service`.
Every mutating endpoint is gated by ``get_current_patient`` (the only
role that can hold a caregiver profile) and trusts the service layer to
verify the caller owns the relationship being mutated.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_patient
from app.schemas.caregiver import (
    ActiveContextResponse,
    AddDependentRequest,
    AddDependentResponse,
    CaregiverProfileResponse,
    ConsentOtpRequest,
    ConsentOtpResponse,
    ConsentOtpVerifyRequest,
    ContextSwitchRequest,
    DependentDetails,
    DependentProfileUpdate,
    DependentSummary,
    RelationshipMutationResponse,
)
from app.services import caregiver_service

router = APIRouter(prefix="/api/caregiver", tags=["caregiver"])


def _client_ip(req: Request) -> Optional[str]:
    """Pulls the requesting IP — trusts the FastAPI request.client.

    Production deployments behind a reverse proxy should swap this for
    the ``X-Forwarded-For`` header. Documented as a TODO so the move is
    a one-line change later.
    """
    return req.client.host if req.client else None


# ── Caregiver profile ─────────────────────────────────────────────────────


@router.get("/profile", response_model=CaregiverProfileResponse)
async def get_my_caregiver_profile(
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> CaregiverProfileResponse:
    """Idempotently returns the signed-in user's caregiver profile.

    Used by the navbar on first "Manage a Dependent" click so the
    profile is created lazily without a separate setup endpoint.
    """
    profile = await caregiver_service.get_or_create_caregiver_profile(user.user_id, db)
    deps = await caregiver_service.list_dependents(user.user_id, db)
    return CaregiverProfileResponse(
        id=profile.id,
        is_caregiver=profile.is_caregiver,
        caregiver_verified=profile.caregiver_verified,
        caregiver_verified_at=profile.caregiver_verified_at,
        max_dependents_allowed=profile.max_dependents_allowed,
        active_dependent_count=len([d for d in deps if d.status == "active"]),
        agreement_version=profile.agreement_version,
    )


# ── Dependent / Relationship management ──────────────────────────────────


@router.get("/dependents", response_model=list[DependentSummary])
async def list_dependents(
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> list[DependentSummary]:
    """List every dependent the signed-in user can manage (any status)."""
    return await caregiver_service.list_dependents(user.user_id, db)


@router.get(
    "/dependents/{patient_id}",
    response_model=DependentDetails,
    responses={403: {"description": "No active relationship for this dependent"}},
)
async def get_dependent(
    patient_id: UUID,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> DependentDetails:
    try:
        return await caregiver_service.get_dependent_details(user.user_id, patient_id, db)
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc


@router.patch(
    "/dependents/{patient_id}",
    response_model=DependentDetails,
    responses={403: {"description": "Missing can_update_profile"}},
)
async def update_dependent(
    patient_id: UUID,
    payload: DependentProfileUpdate,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> DependentDetails:
    try:
        return await caregiver_service.update_dependent_profile(
            caregiver_user_id=user.user_id, patient_id=patient_id, payload=payload, db=db,
        )
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc


@router.post("/relationships", response_model=AddDependentResponse, status_code=status.HTTP_201_CREATED)
async def add_dependent(
    payload: AddDependentRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> AddDependentResponse:
    """Kicks off the add-dependent flow.

    Creates the Patient + Relationship rows, then returns
    ``requires_otp=True`` if the dependent has a phone (frontend
    immediately calls ``/consent/request-otp``) or ``False`` if
    admin-mediated consent is needed.
    """
    try:
        return await caregiver_service.add_dependent(
            caregiver_user_id=user.user_id, payload=payload, db=db,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.delete(
    "/relationships/{relationship_id}",
    response_model=RelationshipMutationResponse,
)
async def revoke_relationship(
    relationship_id: UUID,
    reason: Optional[str] = None,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> RelationshipMutationResponse:
    try:
        return await caregiver_service.revoke_relationship(
            caregiver_user_id=user.user_id, relationship_id=relationship_id,
            reason=reason, db=db,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Consent OTP ──────────────────────────────────────────────────────────


@router.post("/consent/request-otp", response_model=ConsentOtpResponse)
async def request_consent_otp(
    payload: ConsentOtpRequest,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> ConsentOtpResponse:
    try:
        return await caregiver_service.request_consent_otp(
            caregiver_user_id=user.user_id,
            relationship_id=payload.relationship_id,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/consent/verify-otp", response_model=RelationshipMutationResponse)
async def verify_consent_otp(
    payload: ConsentOtpVerifyRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> RelationshipMutationResponse:
    try:
        return await caregiver_service.verify_consent_otp(
            caregiver_user_id=user.user_id,
            relationship_id=payload.relationship_id,
            otp=payload.otp,
            ip=_client_ip(request),
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── Active context ───────────────────────────────────────────────────────


@router.post("/session/switch-context", response_model=ActiveContextResponse)
async def switch_context(
    payload: ContextSwitchRequest,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> ActiveContextResponse:
    """Validates a context switch and returns the resolved context.

    The frontend stores the chosen ``dependent_patient_id`` in
    sessionStorage; this endpoint exists so it can re-validate on each
    new session (tampered sessionStorage values are caught here when
    the next API call needs the context).
    """
    try:
        return await caregiver_service.resolve_active_context(
            caregiver_user_id=user.user_id,
            dependent_patient_id=payload.dependent_patient_id if payload.context_type == "dependent" else None,
            db=db,
        )
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc

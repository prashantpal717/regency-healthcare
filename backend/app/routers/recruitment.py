"""Recruitment / ATS API — AI resume parsing (HITL-gated).

All routes require the ``hr_manager`` or ``admin`` role
(:func:`app.dependencies.get_current_hr`). Transport only — delegates to
:mod:`app.services.recruitment_service` and maps domain errors to HTTP
(``ValueError`` → 400, ``LookupError`` → 404).

The AI parse is a two-step gate: ``POST .../parse`` stages the LLM output as a
*pending* draft; ``POST .../parse/decision`` accepts or rejects it. Nothing the
model produces is trusted until a human accepts (root ``CLAUDE.md`` rule #2).

Endpoint catalogue
------------------
- ``GET  /api/hr/recruitment/requisitions``            — list openings
- ``POST /api/hr/recruitment/requisitions``            — create an opening
- ``GET  /api/hr/recruitment/requisitions/{id}``       — one opening
- ``GET  /api/hr/recruitment/candidates``              — pipeline (filter)
- ``POST /api/hr/recruitment/candidates``              — add a candidate
- ``GET  /api/hr/recruitment/candidates/{id}``         — one candidate
- ``POST /api/hr/recruitment/candidates/{id}/parse``   — AI parse → pending draft
- ``POST /api/hr/recruitment/candidates/{id}/parse/decision`` — accept/reject (HITL)
- ``POST /api/hr/recruitment/candidates/{id}/status``  — move in the pipeline
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.recruitment import (
    CandidateCreate,
    CandidateInfo,
    CandidateStatusUpdate,
    ParseDecision,
    RequisitionCreate,
    RequisitionInfo,
)
from app.services import recruitment_service

router = APIRouter(prefix="/api/hr/recruitment", tags=["recruitment"])


# ── Requisitions ──────────────────────────────────────────────────────
@router.get("/requisitions", response_model=list[RequisitionInfo])
async def list_requisitions(
    status_filter: str | None = Query(None, alias="status"),
    hospital_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[RequisitionInfo]:
    try:
        rows = await recruitment_service.list_requisitions(
            db, status=status_filter, hospital_id=hospital_id
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [RequisitionInfo.model_validate(r) for r in rows]


@router.post("/requisitions", response_model=RequisitionInfo, status_code=status.HTTP_201_CREATED)
async def create_requisition(
    body: RequisitionCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> RequisitionInfo:
    try:
        data = await recruitment_service.create_requisition(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return RequisitionInfo.model_validate(data)


@router.get("/requisitions/{requisition_id}", response_model=RequisitionInfo)
async def get_requisition(
    requisition_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> RequisitionInfo:
    try:
        data = await recruitment_service.get_requisition(db, requisition_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return RequisitionInfo.model_validate(data)


# ── Candidates ────────────────────────────────────────────────────────
@router.get("/candidates", response_model=list[CandidateInfo])
async def list_candidates(
    requisition_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[CandidateInfo]:
    try:
        rows = await recruitment_service.list_candidates(
            db, requisition_id=requisition_id, status=status_filter
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [CandidateInfo.model_validate(c) for c in rows]


@router.post("/candidates", response_model=CandidateInfo, status_code=status.HTTP_201_CREATED)
async def create_candidate(
    body: CandidateCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CandidateInfo:
    try:
        data = await recruitment_service.create_candidate(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CandidateInfo.model_validate(data)


@router.get("/candidates/{candidate_id}", response_model=CandidateInfo)
async def get_candidate(
    candidate_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CandidateInfo:
    try:
        data = await recruitment_service.get_candidate(db, candidate_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CandidateInfo.model_validate(data)


@router.post("/candidates/{candidate_id}/parse", response_model=CandidateInfo)
async def parse_resume(
    candidate_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CandidateInfo:
    """Run the AI resume parser → stages a *pending* draft (not auto-saved)."""
    try:
        data = await recruitment_service.parse_resume(db, candidate_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CandidateInfo.model_validate(data)


@router.post("/candidates/{candidate_id}/parse/decision", response_model=CandidateInfo)
async def decide_parse(
    candidate_id: UUID,
    body: ParseDecision,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CandidateInfo:
    """Accept or reject the pending AI parse draft (the HITL gate)."""
    try:
        data = await recruitment_service.decide_parse(db, candidate_id, body.action, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CandidateInfo.model_validate(data)


@router.post("/candidates/{candidate_id}/status", response_model=CandidateInfo)
async def update_status(
    candidate_id: UUID,
    body: CandidateStatusUpdate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CandidateInfo:
    try:
        data = await recruitment_service.update_status(db, candidate_id, body.status, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CandidateInfo.model_validate(data)

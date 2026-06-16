"""Credentialing & Privileging API (HR programme P3.S1 — healthcare moat).

All routes require ``hr_manager`` / ``admin`` (:func:`get_current_hr`) — the
medical director / HR own credentialing review. Transport only: validates
input, delegates to :mod:`app.services.credentialing_service`, maps domain
errors (``ValueError`` → 400, ``PermissionError`` → 403, ``LookupError`` →
404).

Endpoint catalogue (prefix ``/api/hr/credentialing``)
-----------------------------------------------------
- ``GET  /privileges``                 — catalogue (filter by category/dept)
- ``POST /privileges``                 — add a grantable privilege
- ``GET  /records``                    — credentialing dossiers (queue)
- ``POST /records``                    — open a dossier for review
- ``POST /records/{id}/decision``      — verify / reject (HITL)
- ``GET  /grants``                     — privilege grants (filter)
- ``POST /grants``                     — request a privilege
- ``POST /grants/{id}/decision``       — grant / deny / revoke (HITL)
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.credentialing import (
    CredentialingDecision,
    CredentialingInfo,
    CredentialingOpen,
    GrantDecision,
    GrantInfo,
    GrantRequest,
    PrivilegeCreate,
    PrivilegeSummary,
)
from app.services import credentialing_service

router = APIRouter(prefix="/api/hr/credentialing", tags=["credentialing"])


# ── Privilege catalogue ───────────────────────────────────────────────
@router.get("/privileges", response_model=list[PrivilegeSummary])
async def list_privileges(
    category: str | None = Query(None),
    department_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[PrivilegeSummary]:
    try:
        rows = await credentialing_service.list_privileges(
            db, category=category, department_id=department_id
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [PrivilegeSummary.model_validate(r) for r in rows]


@router.post("/privileges", response_model=PrivilegeSummary, status_code=status.HTTP_201_CREATED)
async def create_privilege(
    body: PrivilegeCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> PrivilegeSummary:
    try:
        data = await credentialing_service.create_privilege(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PrivilegeSummary.model_validate(data)


# ── Credentialing dossiers ────────────────────────────────────────────
@router.get("/records", response_model=list[CredentialingInfo])
async def list_records(
    employee_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[CredentialingInfo]:
    try:
        rows = await credentialing_service.list_records(
            db, employee_id=employee_id, status=status_filter
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [CredentialingInfo.model_validate(r) for r in rows]


@router.post("/records", response_model=CredentialingInfo, status_code=status.HTTP_201_CREATED)
async def open_record(
    body: CredentialingOpen,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CredentialingInfo:
    try:
        data = await credentialing_service.open_record(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CredentialingInfo.model_validate(data)


@router.post("/records/{record_id}/decision", response_model=CredentialingInfo)
async def decide_record(
    record_id: UUID,
    body: CredentialingDecision,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CredentialingInfo:
    try:
        data = await credentialing_service.decide_record(db, record_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CredentialingInfo.model_validate(data)


# ── Privilege grants ──────────────────────────────────────────────────
@router.get("/grants", response_model=list[GrantInfo])
async def list_grants(
    employee_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[GrantInfo]:
    try:
        rows = await credentialing_service.list_grants(
            db, employee_id=employee_id, status=status_filter
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [GrantInfo.model_validate(r) for r in rows]


@router.post("/grants", response_model=GrantInfo, status_code=status.HTTP_201_CREATED)
async def request_grant(
    body: GrantRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> GrantInfo:
    try:
        data = await credentialing_service.request_grant(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return GrantInfo.model_validate(data)


@router.post("/grants/{grant_id}/decision", response_model=GrantInfo)
async def decide_grant(
    grant_id: UUID,
    body: GrantDecision,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> GrantInfo:
    try:
        data = await credentialing_service.decide_grant(db, grant_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return GrantInfo.model_validate(data)

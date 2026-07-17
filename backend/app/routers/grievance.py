"""Grievance ticket endpoints.

- ``POST  /api/grievance``                — submit a new ticket (public, no auth).
- ``GET   /api/grievance``                — list all tickets (admin only).
- ``PATCH /api/grievance/{id}/status``    — update ticket status (admin only).

The submit endpoint is intentionally unauthenticated so anyone
(including non-registered users) can file a complaint.  The list and
status-update endpoints require ``get_current_admin``.

This router contains inline DB logic (no dedicated service) because the
operations are simple CRUD with no business rules beyond status
transitions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_admin
from app.models.grievance_ticket import GrievanceStatus, GrievanceTicket
from app.schemas.grievance import (
    GrievanceResponse,
    GrievanceStatusUpdate,
    GrievanceSubmitRequest,
)

router = APIRouter(prefix="/api/grievance", tags=["grievance"])


@router.post("", response_model=GrievanceResponse, status_code=status.HTTP_201_CREATED)
async def submit_grievance(
    body: GrievanceSubmitRequest,
    db: AsyncSession = Depends(get_db),
) -> GrievanceResponse:
    ticket = GrievanceTicket(
        patient_id=body.patient_id,
        submitter_name=body.submitter_name,
        submitter_email=str(body.submitter_email),
        subject=body.subject,
        description=body.description,
        status=GrievanceStatus.open,
    )
    db.add(ticket)
    await db.commit()
    await db.refresh(ticket)
    return GrievanceResponse.model_validate(ticket)


@router.get("", response_model=list[GrievanceResponse])
async def list_grievances(
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> list[GrievanceResponse]:
    rows = list(
        (
            await db.execute(
                select(GrievanceTicket).order_by(GrievanceTicket.created_at.desc())
            )
        ).scalars().all()
    )
    return [GrievanceResponse.model_validate(r) for r in rows]


@router.patch("/{ticket_id}/status", response_model=GrievanceResponse)
async def update_grievance_status(
    ticket_id: UUID,
    body: GrievanceStatusUpdate,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> GrievanceResponse:
    ticket = (
        await db.execute(select(GrievanceTicket).where(GrievanceTicket.id == ticket_id))
    ).scalar_one_or_none()
    if not ticket:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Grievance ticket not found")

    previous_status = ticket.status
    ticket.status = GrievanceStatus(body.status)
    if body.assigned_to:
        ticket.assigned_to = body.assigned_to
    if ticket.status == GrievanceStatus.resolved:
        ticket.resolved_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(ticket)

    # Feedback ecosystem Phase 2 — "you said, we did": resolving a ticket
    # the detractor loop auto-created notifies the patient. Best-effort,
    # only on the transition into resolved (not on re-saves).
    if ticket.status == GrievanceStatus.resolved and previous_status != GrievanceStatus.resolved:
        from app.services.feedback_service import notify_recovery_resolved

        await notify_recovery_resolved(db, ticket)

    return GrievanceResponse.model_validate(ticket)

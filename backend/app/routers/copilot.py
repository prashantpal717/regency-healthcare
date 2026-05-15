"""Doctor co-pilot endpoints — AI-assisted clinical workflow.

- ``POST  /api/copilot/brief``            — streams a patient brief +
  differential diagnoses (SSE).
- ``POST  /api/copilot/soap``             — streams a SOAP note draft from
  consultation notes (SSE).
- ``PATCH /api/copilot/soap/{id}/approve`` — approve a SOAP draft (HITL).
- ``PATCH /api/copilot/soap/{id}/reject``  — reject a SOAP draft (HITL).

All streaming endpoints return ``text/event-stream`` responses.  The
approve/reject flow enforces human-in-the-loop governance — no
AI-generated note is persisted without explicit doctor action.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.copilot import (
    CopilotBriefRequest,
    SOAPApproveRequest,
    SOAPNoteDetail,
    SOAPRejectRequest,
    SOAPRequest,
)
from app.services import copilot_service

router = APIRouter(prefix="/api/copilot", tags=["copilot"])


@router.post("/brief")
async def get_brief(
    body: CopilotBriefRequest,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    return StreamingResponse(
        copilot_service.brief_and_differentials_stream(body.patient_id, body.chief_complaint, db),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/soap")
async def draft_soap(
    body: SOAPRequest,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    return StreamingResponse(
        copilot_service.soap_stream(body.appointment_id, body.consultation_notes, db),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.patch("/soap/{note_id}/approve", response_model=SOAPNoteDetail)
async def approve_soap(
    note_id: UUID,
    body: SOAPApproveRequest,
    db: AsyncSession = Depends(get_db),
) -> SOAPNoteDetail:
    note = await copilot_service.approve_soap(note_id, body.doctor_notes, db)
    return SOAPNoteDetail.model_validate(note)


@router.patch("/soap/{note_id}/reject", response_model=SOAPNoteDetail)
async def reject_soap(
    note_id: UUID,
    body: SOAPRejectRequest,
    db: AsyncSession = Depends(get_db),
) -> SOAPNoteDetail:
    note = await copilot_service.reject_soap(note_id, body.reason, db)
    return SOAPNoteDetail.model_validate(note)

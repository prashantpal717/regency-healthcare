"""HR Copilot API — advisory, read-only HR assistant (reuses the AI stack).

All routes require the ``hr_manager`` or ``admin`` role
(:func:`app.dependencies.get_current_hr`). Transport only — delegates to
:mod:`app.services.hr_copilot_service` and maps ``ValueError`` → 400.

The copilot is read-only: it answers questions grounded in a live workforce
snapshot and never mutates data, so no HITL gate / audit write is required
(root ``CLAUDE.md`` rule #2 governs AI *mutations*).

Endpoint catalogue
------------------
- ``GET  /api/hr/copilot/context`` — the live HR snapshot (sidebar payload)
- ``POST /api/hr/copilot/ask``     — ask a grounded question
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.hr_copilot import CopilotAsk, CopilotContext, CopilotResponse
from app.services import hr_copilot_service

router = APIRouter(prefix="/api/hr/copilot", tags=["hr-copilot"])


@router.get("/context", response_model=CopilotContext)
async def get_context(
    hospital_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CopilotContext:
    """The live, read-only HR snapshot used to ground the copilot."""
    data = await hr_copilot_service.build_context(db, hospital_id=hospital_id)
    return CopilotContext.model_validate(data)


@router.post("/ask", response_model=CopilotResponse)
async def ask(
    body: CopilotAsk,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CopilotResponse:
    """Answer an HR question grounded in the live workforce snapshot."""
    try:
        data = await hr_copilot_service.ask(
            db,
            question=body.question,
            history=[t.model_dump() for t in body.history],
            language=body.language,
            hospital_id=body.hospital_id,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CopilotResponse.model_validate(data)

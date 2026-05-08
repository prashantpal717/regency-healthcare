from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.aria import ChatRequest, TriageRequest, TriageResponse
from app.services import aria_service

router = APIRouter(prefix="/api/aria", tags=["aria"])


@router.post("/chat")
async def chat(body: ChatRequest) -> StreamingResponse:
    messages = [m.model_dump() for m in body.messages]
    return StreamingResponse(
        aria_service.chat_stream(messages, body.language, body.session_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/triage", response_model=TriageResponse)
async def triage(
    body: TriageRequest,
    db: AsyncSession = Depends(get_db),
) -> TriageResponse:
    result = await aria_service.run_triage(body.symptoms, body.language, db)
    return TriageResponse.model_validate(result)

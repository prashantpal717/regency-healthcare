"""Aria chatbot endpoints — patient-facing AI health companion.

- ``POST /api/aria/chat``    — multi-turn conversational chat (SSE stream).
- ``POST /api/aria/triage``  — symptom → specialty routing (JSON response).

The chat endpoint accepts a full message history and returns a streaming
response.  Emergency keywords in the user's message trigger an
immediate warning with the hospital's emergency phone number.

Triage uses the rule-based ``symptom_router`` (no LLM call) and returns
severity, recommended specialty, and up to 3 suggested doctors.
"""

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

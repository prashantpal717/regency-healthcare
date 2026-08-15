"""WhatsApp Command Centre dashboard reads (Aria-on-WhatsApp Phase 7).

Why this is a separate router from ``routers/whatsapp.py``
----------------------------------------------------------
That router is the Meta webhook: unauthenticated by design, gated on an HMAC of
the raw request body because Meta has no user session. Every endpoint here is
the opposite — a staff read, gated on a user JWT and a role. Two auth models in
one router file is how a route ends up on the wrong one, so they stay apart.

Role gate is ``command_centre`` / ``admin`` via
:func:`get_current_command_centre` — the same identity that reads the Aria-Voice
Command Centre, because it is the same job (watching an AI agent talk to
patients) and inventing a parallel role would fragment the permission model for
no benefit.

Transport only: validates input, delegates to
:mod:`app.services.whatsapp_dashboard_service`, and translates ``LookupError``
→ 404.

DPDP
----
List endpoints return masked numbers only (``•••• 1234``). The two surfaces that
expose a full number or raw message bodies — the conversation drill-down and the
CSV export — write an ``audit_logs`` row *before* responding, with the acting
user's id. That makes "who read this patient's messages, and when" answerable,
which is exactly the accountability DPDP §8 expects of a data fiduciary.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Any, Optional

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_command_centre
from app.models.audit_log import AuditLog
from app.schemas.whatsapp_analytics import (
    WhatsAppBotHealth,
    WhatsAppConversationDetail,
    WhatsAppConversationList,
    WhatsAppFunnels,
    WhatsAppIntentInsights,
    WhatsAppOverview,
    WhatsAppSentimentTrends,
)
from app.services import whatsapp_dashboard_service

router = APIRouter(prefix="/api/whatsapp/analytics", tags=["whatsapp-analytics"])
log = structlog.get_logger()


async def _audit(
    db: AsyncSession,
    *,
    user: CurrentUser,
    action: str,
    resource_id: Optional[uuid.UUID] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Record a staff read of patient message content. Commits its own row.

    Unlike the Phase 1–6 WhatsApp audit rows (``user_id=None``, written by a
    webhook or a scheduler with no actor), these always carry the reading
    user — the whole point is attributing the access to a person.
    """
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user.user_id,
            action=action,
            resource_type="whatsapp_conversation",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )
    await db.commit()


@router.get("/overview", response_model=WhatsAppOverview)
async def overview(
    window_days: int = Query(7, ge=1, le=90),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> WhatsAppOverview:
    """KPIs and chart series for the Overview tab."""
    return await whatsapp_dashboard_service.overview(db, window_days)


@router.get("/conversations", response_model=WhatsAppConversationList)
async def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    phone: Optional[str] = Query(None, max_length=24),
    sentiment: Optional[str] = Query(None, max_length=16),
    intent: Optional[str] = Query(None, max_length=60),
    resolution: Optional[str] = Query(None, max_length=16),
    language: Optional[str] = Query(None, max_length=16),
    escalated: Optional[bool] = None,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> WhatsAppConversationList:
    """Filtered, paginated conversation list. Phone numbers are masked."""
    return await whatsapp_dashboard_service.list_conversations(
        db,
        page=page,
        page_size=page_size,
        date_from=date_from,
        date_to=date_to,
        phone=phone,
        sentiment=sentiment,
        intent=intent,
        resolution=resolution,
        language=language,
        escalated=escalated,
    )


@router.get("/sentiment/trends", response_model=WhatsAppSentimentTrends)
async def sentiment_trends(
    window_days: int = Query(30, ge=1, le=180),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> WhatsAppSentimentTrends:
    """Daily sentiment mix, weekday×hour heatmap, and the flagged queue."""
    return await whatsapp_dashboard_service.sentiment_trends(db, window_days)


@router.get("/intents", response_model=WhatsAppIntentInsights)
async def intent_insights(
    window_days: int = Query(30, ge=1, le=180),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> WhatsAppIntentInsights:
    """Top intents/topics plus the unanswered-question knowledge-gap queue."""
    return await whatsapp_dashboard_service.intent_insights(db, window_days)


@router.get("/funnels", response_model=WhatsAppFunnels)
async def funnels(
    window_days: int = Query(30, ge=1, le=180),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> WhatsAppFunnels:
    """Booking funnel with per-step conversion and drop-off."""
    return await whatsapp_dashboard_service.funnels(db, window_days)


@router.get("/health", response_model=WhatsAppBotHealth)
async def bot_health(
    window_days: int = Query(7, ge=1, le=90),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> WhatsAppBotHealth:
    """Latency percentiles, spend, template delivery quality, derived alerts."""
    return await whatsapp_dashboard_service.bot_health(db, window_days)


@router.get("/conversations/export")
async def export_conversations(
    window_days: int = Query(30, ge=1, le=180),
    sentiment: Optional[str] = Query(None, max_length=16),
    resolution: Optional[str] = Query(None, max_length=16),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> StreamingResponse:
    """CSV of conversation *metadata* for offline analysis. Audited.

    Deliberately exports derived fields only — never ``body_text``, summaries,
    or unmasked numbers. A spreadsheet is the least controlled artefact in a
    hospital: it gets emailed, copied to personal drives, and outlives every
    retention policy the platform enforces. Metadata answers the questions a
    stakeholder actually exports for (volume, containment, sentiment mix) with
    none of that exposure. The drill-down remains the only way to read message
    content, one conversation at a time, each read audited.
    """
    from datetime import timedelta, timezone

    since = datetime.now(timezone.utc) - timedelta(days=window_days)
    listing = await whatsapp_dashboard_service.list_conversations(
        db,
        page=1,
        page_size=100,
        date_from=since,
        sentiment=sentiment,
        resolution=resolution,
    )

    await _audit(
        db,
        user=user,
        action="whatsapp.analytics.exported",
        metadata={
            "window_days": window_days,
            "rows": len(listing.items),
            "sentiment": sentiment,
            "resolution": resolution,
        },
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "conversation_id", "contact_masked", "started_at", "last_message_at",
            "duration_seconds", "messages", "turns", "language", "entry_stage",
            "status", "resolution", "escalated", "fallbacks", "sentiment",
            "sentiment_score", "primary_intent", "est_cost_inr",
        ]
    )
    for row in listing.items:
        writer.writerow(
            [
                row.id, row.wa_id_masked, row.started_at.isoformat(),
                row.last_message_at.isoformat(), row.duration_seconds or "",
                row.message_count, row.turn_count, row.language or "",
                row.entry_stage or "", row.status, row.resolution or "",
                row.escalated, row.fallback_count, row.sentiment or "",
                row.sentiment_score if row.sentiment_score is not None else "",
                row.primary_intent or "", row.est_cost_inr,
            ]
        )
    buffer.seek(0)

    stamp = datetime.now(timezone.utc).date().isoformat()
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="whatsapp-conversations-{stamp}.csv"'
        },
    )


@router.get("/conversations/{conversation_id}", response_model=WhatsAppConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_command_centre),
) -> WhatsAppConversationDetail:
    """Full drill-down: thread, delivery states, per-message analytics.

    This is the one endpoint that returns an unmasked number and raw message
    bodies, so it writes an audit row naming the reader before responding.

    Raises:
        HTTP 404: no such conversation.
    """
    try:
        detail = await whatsapp_dashboard_service.get_conversation(db, conversation_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    await _audit(
        db,
        user=user,
        action="whatsapp.conversation.viewed",
        resource_id=conversation_id,
        # Redacted suffix only — an audit row must not itself become a
        # secondary store of the number it exists to protect.
        metadata={
            "wa_id_suffix": whatsapp_dashboard_service.mask(detail.wa_id),
            "messages": len(detail.messages),
        },
    )
    return detail

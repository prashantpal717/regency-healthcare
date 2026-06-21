"""AI Analytics platform API — leadership chat (build milestone M1).

All routes require the ``leadership_analytics`` or ``admin`` role
(:func:`app.dependencies.get_current_analytics_user`). Transport only —
delegates to :mod:`app.services.analytics_service` and maps domain errors to
HTTP status codes.

Endpoint catalogue
------------------
- ``GET  /api/analytics/health`` — model-config seam + fail-closed guard state
- ``POST /api/analytics/ask``    — ask one grounded analytics question

Data category & audit
---------------------
The analytics layer is read-only and answers are grounded in query results
(no AI mutation, so root ``CLAUDE.md`` rule #2's HITL gate is satisfied
trivially). Every request — answered, blocked, or no-data — writes one
immutable ``analytics_audit`` row inside the service (not via
``AuditMiddleware``, which only covers ``/api/patients/*``).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.errors import AnalyticsConfigError
from app.database import get_db
from app.dependencies import CurrentUser, get_current_analytics_user
from app.schemas.analytics import (
    AnalyticsAnswer,
    AnalyticsAsk,
    AnalyticsAuditEntry,
    AnalyticsHealth,
    MetricDefinition,
)
from app.services import analytics_service

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/health", response_model=AnalyticsHealth)
async def get_health(
    user: CurrentUser = Depends(get_current_analytics_user),
) -> AnalyticsHealth:
    """Report which model/provider is active and whether inference is permitted.

    Surfaces the model-config seam (provider, model, endpoint geography) and
    the fail-closed guard verdict for the configured database — the quickest
    way to confirm, in a demo, that OpenAI is bound to synthetic data only.
    """
    return AnalyticsHealth.model_validate(analytics_service.health())


@router.get("/metrics", response_model=list[MetricDefinition])
async def list_metrics(
    domain: str | None = None,
    user: CurrentUser = Depends(get_current_analytics_user),
) -> list[MetricDefinition]:
    """List certified metric definitions (the "how was this calculated?" data).

    Optional ``?domain=`` filter. Each entry carries the reviewed canonical SQL,
    bilingual labels, grain, tables, and governance metadata — the backend for
    the UI's metric-definition surface.
    """
    return [MetricDefinition.model_validate(m) for m in analytics_service.list_metrics(domain)]


@router.get("/audit", response_model=list[AnalyticsAuditEntry])
async def get_audit(
    limit: int = 20,
    user: CurrentUser = Depends(get_current_analytics_user),
    db: AsyncSession = Depends(get_db),
) -> list[AnalyticsAuditEntry]:
    """Return recent analytics audit rows (newest first) for the audit view."""
    rows = await analytics_service.recent_audit(db, limit=limit)
    return [AnalyticsAuditEntry.model_validate(r) for r in rows]


@router.post("/ask", response_model=AnalyticsAnswer)
async def ask(
    body: AnalyticsAsk,
    request: Request,
    user: CurrentUser = Depends(get_current_analytics_user),
    db: AsyncSession = Depends(get_db),
) -> AnalyticsAnswer:
    """Ask one analytics question; returns a grounded answer + evidence.

    Auth:
        Requires ``leadership_analytics`` or ``admin``. Data scoping is
        enforced independently by the per-domain allow-list (from M2).

    Raises:
        HTTP 400: Empty question.
        HTTP 503: Residency guard tripped (e.g. a non-in-region provider is
            configured against real data) — fail-closed, not a silent answer.
    """
    rid_raw = getattr(request.state, "request_id", None)
    try:
        request_id = uuid.UUID(rid_raw) if rid_raw else None
    except (ValueError, TypeError):
        request_id = None

    try:
        data = await analytics_service.ask(
            db,
            question=body.question,
            language=body.language,
            role=user.role,
            user_id=user.user_id,
            request_id=request_id,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except AnalyticsConfigError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc

    return AnalyticsAnswer.model_validate(data)

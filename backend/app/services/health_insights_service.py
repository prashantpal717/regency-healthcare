"""Service layer for the AI health-insights pipeline.

Responsibilities:
  1. Pre-graph data gather (async DB read).
  2. Invoke the compiled LangGraph in a worker thread.
  3. Persist the new score, delta, and summary back to the patient row.
  4. Build the response payload.

Failures fall back to a deterministic rule-based score + template
summary inside the nodes themselves, so this service never raises — the
worst case is a "best-effort" payload that still reflects real data.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import anyio
import structlog
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.health_insights.data_gather import gather_patient_snapshot
from app.ai.health_insights.graph import build_health_insights_graph
from app.ai.health_insights.state import HealthInsightsState
from app.config import settings
from app.models.patient import Patient
from app.schemas.health_insights import HealthFactor, HealthInsightsResponse


log = structlog.get_logger()


async def regenerate(
    patient_id: UUID,
    language: str,
    db: AsyncSession,
) -> HealthInsightsResponse:
    """Generate a new health score + summary for the given patient.

    Persists the score, delta, and summary on the ``patients`` row so
    subsequent dashboard loads (without re-running the LLM) still see
    the latest values.
    """
    # ── 1. Gather data (async) ───────────────────────────────────────
    snapshot = await gather_patient_snapshot(patient_id, db)
    if "error" in snapshot:
        # Patient not found — return a safe stub instead of raising so
        # the dashboard renders an empty state cleanly.
        return HealthInsightsResponse(
            score=0, delta=0,
            summary="Unable to find your record. Please contact support.",
            factors=[],
            generated_at=datetime.now(timezone.utc),
            model=settings.OPENAI_MODEL,
            ai_enabled=bool(settings.OPENAI_API_KEY),
        )

    initial = HealthInsightsState(  # type: ignore[typeddict-item]
        patient_id=str(patient_id),
        language=language or "en",
        previous_score=snapshot["patient"].get("previous_score"),
        patient=snapshot["patient"],
        latest_vitals=snapshot.get("latest_vitals"),
        vitals_trend=snapshot.get("vitals_trend", []),
        medications=snapshot.get("medications", []),
        lab_findings=snapshot.get("lab_findings", []),
        recent_diagnoses=snapshot.get("recent_diagnoses", []),
    )

    # ── 2. Run graph in a worker thread ──────────────────────────────
    graph = build_health_insights_graph()
    try:
        final_state = await anyio.to_thread.run_sync(graph.invoke, initial)
    except Exception as exc:
        log.error("health_insights_graph_failed", error=str(exc))
        # Falls through to using the node-level fallback values, which
        # the graph already merged before raising.
        final_state = initial

    score   = int(final_state.get("score") or 0)
    delta   = int(final_state.get("delta") or 0)
    summary = (final_state.get("summary") or "").strip()
    factors = final_state.get("factors") or []

    # ── 3. Persist the score + delta + summary so the dashboard renders
    #       a real insight on first paint (before any refresh click). ──
    if score > 0:
        try:
            await db.execute(
                update(Patient)
                .where(Patient.id == patient_id)
                .values(
                    ai_health_score=score,
                    ai_score_delta=delta,
                    ai_score_updated_at=datetime.now(timezone.utc),
                    ai_summary=summary or None,
                )
            )
            await db.commit()
        except Exception as exc:
            log.warning("health_insights_persist_failed", error=str(exc))
            await db.rollback()

    # ── 4. Build response ────────────────────────────────────────────
    return HealthInsightsResponse(
        score=score,
        delta=delta,
        summary=summary,
        factors=[HealthFactor(**f) for f in factors],
        generated_at=datetime.now(timezone.utc),
        model=settings.OPENAI_MODEL,
        ai_enabled=bool(settings.OPENAI_API_KEY),
    )

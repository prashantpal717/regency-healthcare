"""Service layer for the AI Analytics platform (build milestone M1).

Orchestrates one analytics turn: enforce the fail-closed residency guard →
run the LangGraph pipeline → write the append-only ``analytics_audit`` row →
return the answer. Framework-agnostic (no FastAPI imports) per the services
``CLAUDE.md`` invariant; raises plain exceptions for the router to map.

M1 runs the skeleton graph (guardrail → stub responder) without an LLM or DB
query, so no real numbers are produced yet — but the guard, the audit write,
and the model-config seam are fully live and demonstrable.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.graph import build_analytics_graph
from app.analytics.guards import assert_inference_allowed, is_synthetic_database
from app.analytics.model_config import active_model_config
from app.analytics.semantic import get_metrics
from app.config import settings
from app.models.analytics_audit import AnalyticsAudit

log = structlog.get_logger()


def list_metrics(domain: str | None = None) -> list[dict[str, Any]]:
    """Return certified metric definitions — the "how was this calculated?" data.

    Powers the transparency surface: each entry exposes the reviewed canonical
    SQL, bilingual labels, grain, tables, owner/approver, and version. Optional
    ``domain`` filter; defaults to all registered domains.
    """
    from app.analytics.domains import REGISTRY

    domains = [domain] if domain else list(REGISTRY)
    out: list[dict[str, Any]] = []
    for dkey in domains:
        for metric in get_metrics(dkey):
            out.append(
                {
                    "key": metric.key,
                    "domain": metric.domain,
                    "label_en": metric.label_en,
                    "label_hi": metric.label_hi,
                    "description": metric.description,
                    "unit": metric.unit,
                    "grain": list(metric.grain),
                    "tables": list(metric.tables),
                    "sql": metric.sql,
                    "owner": metric.owner,
                    "approved_by": metric.approved_by,
                    "version": metric.version,
                    "status": metric.status,
                }
            )
    return out


def health() -> dict[str, Any]:
    """Report the model-config seam + fail-closed guard status (no LLM call)."""
    cfg = active_model_config()
    synthetic = is_synthetic_database(settings.DATABASE_URL)
    return {
        "provider": cfg.provider,
        "model": cfg.model,
        "geography": cfg.geography,
        "region": cfg.region,
        "allowed_for_real_data": cfg.allowed_for_real_data,
        "synthetic_database": synthetic,
        # Inference is permitted iff data is synthetic OR the config is
        # real-data-safe — the exact predicate the guard enforces.
        "inference_allowed": synthetic or cfg.allowed_for_real_data,
    }


async def recent_audit(db: AsyncSession, *, limit: int = 20) -> list[dict[str, Any]]:
    """Return the most recent analytics audit rows (newest first).

    Powers the demo's audit view: who asked what, the generated SQL, tables
    touched, row count, result hash, decision, and model — the compliance
    record made tangible. Read-only.
    """
    limit = max(1, min(limit, 200))
    stmt = select(AnalyticsAudit).order_by(AnalyticsAudit.timestamp.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": str(r.id),
            "timestamp": r.timestamp.isoformat() if r.timestamp else None,
            "role": r.role,
            "language": r.language,
            "question": r.question,
            "route": r.route,
            "intent": r.intent,
            "decision": r.decision,
            "blocked_reason": r.blocked_reason,
            "domains": r.domains,
            "generated_sql": r.generated_sql,
            "tables_touched": r.tables_touched,
            "row_count": r.row_count,
            "result_hash": r.result_hash,
            "metrics_used": r.metrics_used,
            "certified": r.certified,
            "provider": r.provider,
            "model": r.model,
            "latency_ms": r.latency_ms,
        }
        for r in rows
    ]


async def ask(
    db: AsyncSession,
    *,
    question: str,
    language: str = "en",
    role: str | None = None,
    user_id: uuid.UUID | None = None,
    request_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Answer one analytics question and write its audit row.

    Args:
        db: Async session (used only for the audit write in M1).
        question: The natural-language question.
        language: ``"en"`` or ``"hi"``.
        role: Caller's role, for RBAC/output-filtering (used from M2) + audit.
        user_id: Caller's user UUID, for audit attribution.
        request_id: Correlation id from ``RequestIDMiddleware``.

    Returns:
        A dict matching :class:`app.schemas.analytics.AnalyticsAnswer`.

    Raises:
        ValueError: Empty question.
        AnalyticsConfigError: Provider not allowed for the configured database
            (fail-closed residency guard).
    """
    if not question or not question.strip():
        raise ValueError("Question must not be empty")

    # Fail-closed BEFORE any model/graph work: a non-in-region provider must
    # never run against real data. On synthetic SQLite (MVP) this is a no-op.
    cfg = assert_inference_allowed()

    started = time.perf_counter()
    graph = build_analytics_graph()
    result: dict[str, Any] = await graph.ainvoke(
        {"question": question.strip(), "language": language, "role": role or ""}
    )
    latency_ms = int((time.perf_counter() - started) * 1000)

    answer = {
        "answer": result.get("answer", ""),
        "decision": result.get("decision", "no_data"),
        "route": result.get("route"),
        "blocked_reason": result.get("blocked_reason"),
        "domains": result.get("domains", []),
        "generated_sql": result.get("generated_sql", {}),
        "tables_touched": result.get("tables_touched", []),
        "row_count": result.get("row_count"),
        "metrics_used": result.get("metrics_used", []),
        "certified": bool(result.get("certified", False)),
        "intent": result.get("intent"),
        "plan": result.get("plan", []),
        # Output-filtered result sets — the chart layer's input. Rows have
        # already passed the per-role output filter; capped for payload size.
        "results": [
            {
                "domain": o["domain"],
                "label_en": o["label_en"],
                "label_hi": o["label_hi"],
                "metric_key": o.get("metric_key"),
                "metric_label_en": o.get("metric_label_en"),
                "metric_label_hi": o.get("metric_label_hi"),
                "unit": o.get("unit", ""),
                "columns": o["columns"],
                "rows": o["rows"][:50],
            }
            for o in result.get("domain_outputs", [])
        ],
        "suggestions": result.get("suggestions", []),
    }

    await _write_audit(
        db,
        question=question.strip(),
        language=language,
        role=role,
        user_id=user_id,
        request_id=request_id,
        cfg_provider=cfg.provider,
        cfg_model=cfg.model,
        latency_ms=latency_ms,
        result=result,
    )

    return answer


async def _write_audit(
    db: AsyncSession,
    *,
    question: str,
    language: str,
    role: str | None,
    user_id: uuid.UUID | None,
    request_id: uuid.UUID | None,
    cfg_provider: str,
    cfg_model: str,
    latency_ms: int,
    result: dict[str, Any],
) -> None:
    """Write the append-only audit row. Best-effort in M1.

    P3 hardens this into a fail-closed, hash-chained write (no answer is
    returned without a durable audit record). For M1 we mirror the existing
    ``AuditMiddleware`` convention: log a warning on failure, never block the
    response.
    """
    try:
        entry = AnalyticsAudit(
            user_id=user_id,
            role=role,
            language=language,
            question=question,
            intent=result.get("intent"),
            route=result.get("route"),
            decision=result.get("decision", "no_data"),
            blocked_reason=result.get("blocked_reason"),
            domains=result.get("domains", []),
            generated_sql=result.get("generated_sql", {}),
            tables_touched=result.get("tables_touched", []),
            row_count=result.get("row_count"),
            result_hash=result.get("result_hash"),
            metrics_used=result.get("metrics_used", []),
            certified=bool(result.get("certified", False)),
            provider=cfg_provider,
            model=cfg_model,
            latency_ms=latency_ms,
            request_id=request_id,
        )
        db.add(entry)
        await db.commit()
    except Exception as exc:  # noqa: BLE001 — audit must not break the response
        await db.rollback()
        log.warning("analytics_audit_write_failed", error=str(exc))

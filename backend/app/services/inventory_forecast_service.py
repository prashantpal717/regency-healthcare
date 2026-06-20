"""Inventory portal Phase 6 — AI demand forecasting (HITL).

Vendor-agnostic per ``services/CLAUDE.md``: domain errors only, no FastAPI.

Forecast quantities are computed **statistically** from recent outflow; the
LLM (via :func:`app.ai.get_llm_client`, offline-safe) contributes a short
procurement briefing. Every suggestion is a ``pending`` :class:`DemandForecast`
row — **never auto-ordered** (root CLAUDE.md rule #2). Accepting one raises a
*draft* requisition for human review; dismissing discards it.
"""

from __future__ import annotations

import math
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.models.audit_log import AuditLog
from app.models.inventory_portal import (
    DemandForecast,
    ForecastStatus,
    InventoryItem,
    ItemStatus,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    RequisitionStatus,
    Store,
)
from app.schemas.inventory_portal import ForecastGenerateResponse, ForecastRow
from app.services.inventory_analytics_service import _outflow_by_item
from app.services.inventory_portal_service import _on_hand_by_item

_WINDOW_DAYS = 90
_SAFETY_DAYS = 7


def _audit(db, *, user_id, action, resource_type, resource_id, metadata=None) -> None:
    db.add(AuditLog(id=uuid.uuid4(), user_id=user_id, action=action,
                    resource_type=resource_type, resource_id=resource_id, metadata_=metadata or {}))


async def _ai_briefing(suggestions: list[dict]) -> str:
    """Ask the LLM for a short procurement briefing; deterministic fallback."""
    if not suggestions:
        return "No reorder suggestions this cycle — stock cover looks adequate."
    top = suggestions[:8]
    fallback = (
        f"{len(suggestions)} items below projected demand cover. Priorities: "
        + ", ".join(f"{s['name']} (order {s['qty']})" for s in top[:3])
        + ". Review and accept to raise requisitions."
    )
    try:
        client = get_llm_client()
        lines = "\n".join(
            f"- {s['name']}: ~{s['avg']:.1f}/day, on-hand {s['on_hand']}, suggest {s['qty']}" for s in top
        )
        text = await client.complete(
            system=(
                "You are a hospital supply-chain analyst. In 2-3 sentences, summarise the "
                "procurement priorities from the data. Do not invent items or numbers. These are "
                "suggestions for a human to review — never imply auto-ordering."
            ),
            messages=[{"role": "user", "content": f"Reorder candidates (90-day usage):\n{lines}"}],
        )
        return (text or "").strip() or fallback
    except Exception:
        return fallback


async def generate_forecasts(
    db: AsyncSession, hospital_id: UUID, user_id: Optional[UUID]
) -> ForecastGenerateResponse:
    """Recompute pending forecasts for a hospital from recent outflow."""
    today = date.today()
    rollup = await _on_hand_by_item(db, hospital_id)
    outflow = await _outflow_by_item(db, hospital_id, today - timedelta(days=_WINDOW_DAYS))

    # Clear prior *pending* forecasts (accepted/dismissed are kept as history).
    existing = (
        await db.execute(
            select(DemandForecast).where(
                DemandForecast.hospital_id == hospital_id,
                DemandForecast.status == ForecastStatus.pending,
            )
        )
    ).scalars().all()
    for f in existing:
        await db.delete(f)

    items = (
        await db.execute(select(InventoryItem).where(InventoryItem.status == ItemStatus.active))
    ).scalars().all()

    created: list[DemandForecast] = []
    summary: list[dict] = []
    for item in items:
        total_out = outflow.get(item.id, 0)
        if total_out <= 0:
            continue
        avg_daily = total_out / _WINDOW_DAYS
        on_hand = rollup.get(item.id, (0, 0, 0))[0]
        lead = 7
        cover_days = lead + _SAFETY_DAYS
        target = math.ceil(avg_daily * cover_days)
        suggested = max(0, target - on_hand)
        if suggested <= 0:
            continue
        rationale = (
            f"90-day usage {total_out} (~{avg_daily:.1f}/day). Cover {cover_days}d needs ~{target}; "
            f"on-hand {on_hand} → suggest ordering {suggested}."
        )
        fc = DemandForecast(
            hospital_id=hospital_id, item_id=item.id, window_days=_WINDOW_DAYS, total_out=total_out,
            avg_daily_use=round(avg_daily, 3), on_hand=on_hand, lead_time_days=lead,
            suggested_order_qty=suggested, rationale=rationale, status=ForecastStatus.pending,
            created_by=user_id,
        )
        db.add(fc)
        created.append(fc)
        summary.append({"name": item.name_en, "qty": suggested, "avg": avg_daily, "on_hand": on_hand})

    briefing = await _ai_briefing(sorted(summary, key=lambda s: s["qty"], reverse=True))
    await db.flush()
    _audit(db, user_id=user_id, action="generate_forecasts", resource_type="inventory_demand_forecast",
           resource_id=uuid.uuid4(), metadata={"hospital_id": str(hospital_id), "generated": len(created)})
    await db.commit()

    rows = [await _forecast_row(db, f) for f in created]
    rows.sort(key=lambda r: r.suggested_order_qty, reverse=True)
    return ForecastGenerateResponse(generated=len(created), briefing=briefing, forecasts=rows)


async def list_forecasts(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None, status: Optional[str] = None
) -> list[ForecastRow]:
    stmt = select(DemandForecast).order_by(DemandForecast.suggested_order_qty.desc())
    if hospital_id is not None:
        stmt = stmt.where(DemandForecast.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(DemandForecast.status == status)
    return [await _forecast_row(db, f) for f in (await db.execute(stmt)).scalars().all()]


async def accept_forecast(db: AsyncSession, forecast_id: UUID, user_id: Optional[UUID]) -> ForecastRow:
    """HITL accept → raise a DRAFT requisition (never orders directly)."""
    fc = await db.get(DemandForecast, forecast_id)
    if fc is None:
        raise LookupError("Forecast not found")
    if fc.status != ForecastStatus.pending:
        raise ValueError(f"Forecast is {fc.status.value}, cannot accept")

    # Procurement requisition is raised against the hospital's first store.
    store = await db.scalar(
        select(Store).where(Store.hospital_id == fc.hospital_id, Store.is_active.is_(True)).order_by(Store.created_at)
    )
    if store is None:
        raise ValueError("No active store to raise a requisition against")

    year = date.today().year
    prefix = f"REQ-{year}-"
    n = await db.scalar(
        select(func.count(PurchaseRequisition.id)).where(PurchaseRequisition.requisition_number.like(f"{prefix}%"))
    ) or 0
    req = PurchaseRequisition(
        requisition_number=f"{prefix}{n + 1:06d}", hospital_id=fc.hospital_id, store_id=store.id,
        status=RequisitionStatus.pending, raised_by=user_id,
        notes=f"Auto-suggested from demand forecast (suggest {fc.suggested_order_qty}).",
    )
    db.add(req)
    await db.flush()
    db.add(PurchaseRequisitionLine(requisition_id=req.id, item_id=fc.item_id, quantity=fc.suggested_order_qty))

    fc.status = ForecastStatus.accepted
    fc.decided_by = user_id
    fc.decided_at = datetime.now(timezone.utc)
    fc.requisition_id = req.id
    _audit(db, user_id=user_id, action="accept_forecast", resource_type="inventory_demand_forecast",
           resource_id=fc.id, metadata={"item_id": str(fc.item_id), "suggested": fc.suggested_order_qty,
                                        "requisition_number": req.requisition_number})
    await db.commit()
    return await _forecast_row(db, fc)


async def dismiss_forecast(db: AsyncSession, forecast_id: UUID, user_id: Optional[UUID]) -> ForecastRow:
    """HITL dismiss → discard the suggestion."""
    fc = await db.get(DemandForecast, forecast_id)
    if fc is None:
        raise LookupError("Forecast not found")
    if fc.status != ForecastStatus.pending:
        raise ValueError(f"Forecast is {fc.status.value}, cannot dismiss")
    fc.status = ForecastStatus.dismissed
    fc.decided_by = user_id
    fc.decided_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="dismiss_forecast", resource_type="inventory_demand_forecast",
           resource_id=fc.id, metadata={"item_id": str(fc.item_id)})
    await db.commit()
    return await _forecast_row(db, fc)


async def _forecast_row(db: AsyncSession, fc: DemandForecast) -> ForecastRow:
    item = await db.get(InventoryItem, fc.item_id)
    row = ForecastRow.model_validate(fc)
    row.item_code = item.item_code if item else ""
    row.item_name_en = item.name_en if item else ""
    return row

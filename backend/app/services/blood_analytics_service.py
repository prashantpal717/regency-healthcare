"""Blood Bank — analytics, operational alerts, and compliance exports (Phase 3).

Read-only roll-ups over the existing blood-bank tables (no schema change):

    get_analytics  — collection-vs-demand, wastage rate, vein-to-issue TAT,
                     donor retention, component/group distribution, the daily
                     collection trend, and request status/priority breakdowns.
    get_alerts     — the operational alert surface: low stock by group, units
                     expiring soon, and donors due for recall. (This is the
                     notification surface; DLT-registered SMS dispatch is a
                     later integration — see docs/compliance.md.)
    export_*       — eRaktKosh/NABH-aligned CSV registers (donors, stock,
                     issue/transfusion).

No FastAPI imports. Datetimes from SQLite are tz-naive, so anything compared
against an aware ``now()`` is normalised via ``_aware`` (as in the inventory
service).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.blood_bank import (
    BloodDonation,
    BloodDonor,
    BloodGroup,
    BloodRequest,
    BloodTransfusion,
    BloodUnit,
    BloodUnitStatus,
    DonorStatus,
)
from app.services.blood_donor_service import compute_eligibility

# Default lookback window for trend/throughput analytics.
DEFAULT_WINDOW_DAYS = 30
# A blood group is "low stock" below this many available units.
LOW_STOCK_THRESHOLD = 5
# Units within this many days of expiry are flagged.
EXPIRING_SOON_DAYS = 7

_ALL_GROUPS = [g.value for g in BloodGroup]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _scope(stmt: Any, model: Any, hospital_id: Optional[UUID]) -> Any:
    return stmt.where(model.hospital_id == hospital_id) if hospital_id else stmt


async def get_analytics(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    days: int = DEFAULT_WINDOW_DAYS,
) -> dict[str, Any]:
    """Compute the blood-bank analytics roll-up over the last ``days`` days."""
    now = _now()
    start = now - timedelta(days=days)

    # Throughput in the window.
    donations_in_window = (
        await db.execute(
            _scope(
                select(func.count(BloodDonation.id)).where(BloodDonation.donation_date >= start),
                BloodDonation, hospital_id,
            )
        )
    ).scalar_one()
    requests_in_window = (
        await db.execute(
            _scope(
                select(func.count(BloodRequest.id)).where(BloodRequest.created_at >= start),
                BloodRequest, hospital_id,
            )
        )
    ).scalar_one()
    units_requested = (
        await db.execute(
            _scope(
                select(func.coalesce(func.sum(BloodRequest.units_required), 0)).where(
                    BloodRequest.created_at >= start
                ),
                BloodRequest, hospital_id,
            )
        )
    ).scalar_one()
    units_issued = (
        await db.execute(
            select(func.count(BloodTransfusion.id)).where(BloodTransfusion.issued_at >= start)
        )
    ).scalar_one()

    # Wastage rate (discarded + expired over all non-quarantine units).
    total_units = (
        await db.execute(_scope(select(func.count(BloodUnit.id)), BloodUnit, hospital_id))
    ).scalar_one()
    wasted = (
        await db.execute(
            _scope(
                select(func.count(BloodUnit.id)).where(
                    BloodUnit.status.in_([BloodUnitStatus.discarded, BloodUnitStatus.expired])
                ),
                BloodUnit, hospital_id,
            )
        )
    ).scalar_one()
    wastage_rate = round(wasted / total_units, 4) if total_units else 0.0

    # Vein-to-issue TAT (donation → issue), averaged in Python.
    tat_rows = (
        await db.execute(
            select(BloodDonation.donation_date, BloodTransfusion.issued_at)
            .select_from(BloodTransfusion)
            .join(BloodUnit, BloodTransfusion.unit_id == BloodUnit.id)
            .join(BloodDonation, BloodUnit.donation_id == BloodDonation.id)
            .where(BloodTransfusion.issued_at.is_not(None))
        )
    ).all()
    tat_hours = [
        (_aware(issued) - _aware(donated)).total_seconds() / 3600
        for donated, issued in tat_rows
        if donated and issued
    ]
    avg_tat_hours = round(sum(tat_hours) / len(tat_hours), 1) if tat_hours else 0.0

    # Donor retention — share of donors who have given more than once.
    total_donors = (await db.execute(select(func.count(BloodDonor.id)))).scalar_one()
    repeat_donors = (
        await db.execute(
            select(func.count(BloodDonor.id)).where(BloodDonor.total_donations >= 2)
        )
    ).scalar_one()
    retention_rate = round(repeat_donors / total_donors, 4) if total_donors else 0.0

    # Available stock distribution by component + group.
    comp_rows = (
        await db.execute(
            _scope(
                select(BloodUnit.component_type, func.count(BloodUnit.id)).where(
                    BloodUnit.status == BloodUnitStatus.available
                ),
                BloodUnit, hospital_id,
            ).group_by(BloodUnit.component_type)
        )
    ).all()
    component_distribution = {c.value: n for c, n in comp_rows}

    group_rows = (
        await db.execute(
            _scope(
                select(BloodUnit.blood_group, func.count(BloodUnit.id)).where(
                    BloodUnit.status == BloodUnitStatus.available
                ),
                BloodUnit, hospital_id,
            ).group_by(BloodUnit.blood_group)
        )
    ).all()
    group_distribution = {g.value: 0 for g in BloodGroup}
    for g, n in group_rows:
        group_distribution[g.value] = n

    # Daily collection trend (oldest → newest).
    daily_rows = (
        await db.execute(
            _scope(
                select(BloodDonation.donation_date).where(BloodDonation.donation_date >= start),
                BloodDonation, hospital_id,
            )
        )
    ).all()
    buckets: dict[str, int] = {}
    for i in range(days):
        d = (now - timedelta(days=days - 1 - i)).date().isoformat()
        buckets[d] = 0
    for (dd,) in daily_rows:
        key = _aware(dd).date().isoformat()
        if key in buckets:
            buckets[key] += 1
    daily_collections = [{"date": k, "count": v} for k, v in buckets.items()]

    # Request breakdowns.
    status_rows = (
        await db.execute(
            _scope(select(BloodRequest.status, func.count(BloodRequest.id)), BloodRequest, hospital_id)
            .group_by(BloodRequest.status)
        )
    ).all()
    priority_rows = (
        await db.execute(
            _scope(select(BloodRequest.priority, func.count(BloodRequest.id)), BloodRequest, hospital_id)
            .group_by(BloodRequest.priority)
        )
    ).all()

    return {
        "window_days": days,
        "donations_in_window": donations_in_window,
        "requests_in_window": requests_in_window,
        "units_requested": units_requested,
        "units_issued": units_issued,
        "wastage_rate": wastage_rate,
        "wasted_units": wasted,
        "total_units": total_units,
        "avg_tat_hours": avg_tat_hours,
        "retention_rate": retention_rate,
        "repeat_donors": repeat_donors,
        "total_donors": total_donors,
        "component_distribution": component_distribution,
        "group_distribution": group_distribution,
        "daily_collections": daily_collections,
        "requests_by_status": {s.value: n for s, n in status_rows},
        "requests_by_priority": {p.value: n for p, n in priority_rows},
    }


async def get_public_availability(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None
) -> list[dict[str, Any]]:
    """Group-wise available-unit counts for the PUBLIC widget — no PII.

    Returns all eight ABO/Rh groups (zero-filled) with a coarse status flag
    (``out`` / ``low`` / ``available``) so the public page can colour them.
    """
    rows = (
        await db.execute(
            _scope(
                select(BloodUnit.blood_group, func.count(BloodUnit.id)).where(
                    BloodUnit.status == BloodUnitStatus.available
                ),
                BloodUnit, hospital_id,
            ).group_by(BloodUnit.blood_group)
        )
    ).all()
    counts = dict.fromkeys(_ALL_GROUPS, 0)
    for g, n in rows:
        counts[g.value if hasattr(g, "value") else str(g)] = n

    def _status(n: int) -> str:
        if n == 0:
            return "out"
        if n < LOW_STOCK_THRESHOLD:
            return "low"
        return "available"

    return [
        {"blood_group": g, "available": counts[g], "status": _status(counts[g])}
        for g in _ALL_GROUPS
    ]


async def get_alerts(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None
) -> dict[str, Any]:
    """Compute the operational alert surface (low stock, expiring, recall)."""
    now = _now()

    # Low stock by group (available across all components).
    group_rows = (
        await db.execute(
            _scope(
                select(BloodUnit.blood_group, func.count(BloodUnit.id)).where(
                    BloodUnit.status == BloodUnitStatus.available
                ),
                BloodUnit, hospital_id,
            ).group_by(BloodUnit.blood_group)
        )
    ).all()
    avail_by_group = {g.value: 0 for g in BloodGroup}
    for g, n in group_rows:
        avail_by_group[g.value] = n
    low_stock = [
        {"blood_group": grp, "available": cnt}
        for grp, cnt in avail_by_group.items()
        if cnt < LOW_STOCK_THRESHOLD
    ]

    # Units expiring soon.
    expiring_rows = list(
        (
            await db.execute(
                _scope(
                    select(BloodUnit).where(
                        BloodUnit.status == BloodUnitStatus.available,
                        BloodUnit.expiry_date >= now,
                        BloodUnit.expiry_date <= now + timedelta(days=EXPIRING_SOON_DAYS),
                    ),
                    BloodUnit, hospital_id,
                ).order_by(BloodUnit.expiry_date.asc())
            )
        ).scalars().all()
    )
    expiring = [
        {
            "unit_number": u.unit_number,
            "component_type": u.component_type.value,
            "blood_group": u.blood_group.value,
            "expiry_date": u.expiry_date.isoformat(),
            "days_to_expiry": (_aware(u.expiry_date) - now).days,
        }
        for u in expiring_rows
    ]

    # Donors due for recall — active, have donated before, now eligible again.
    donor_rows = list(
        (
            await db.execute(
                select(BloodDonor).where(
                    BloodDonor.status == DonorStatus.active,
                    BloodDonor.last_donation_date.is_not(None),
                )
            )
        ).scalars().all()
    )
    recall = []
    for d in donor_rows:
        if compute_eligibility(d)["eligible"]:
            recall.append(
                {
                    "donor_code": d.donor_code,
                    "full_name": d.full_name,
                    "blood_group": d.blood_group.value if d.blood_group else None,
                    "last_donation_date": d.last_donation_date.isoformat() if d.last_donation_date else None,
                }
            )

    return {
        "low_stock": low_stock,
        "expiring": expiring,
        "expiring_count": len(expiring),
        "recall_donors": recall[:50],
        "recall_count": len(recall),
    }


# ── eRaktKosh / NABH CSV exports ──────────────────────────────────────────────


def _csv(headers: list[str], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue()


async def export_donor_register(db: AsyncSession) -> str:
    rows = list((await db.execute(select(BloodDonor).order_by(BloodDonor.donor_code))).scalars().all())
    return _csv(
        ["Donor Code", "Name", "Blood Group", "Gender", "Mobile", "Total Donations",
         "Last Donation", "Status"],
        [
            [d.donor_code, d.full_name, d.blood_group.value if d.blood_group else "",
             d.gender.value if d.gender else "", d.mobile or "", d.total_donations,
             d.last_donation_date.isoformat() if d.last_donation_date else "", d.status.value]
            for d in rows
        ],
    )


async def export_stock_register(db: AsyncSession) -> str:
    rows = list(
        (await db.execute(select(BloodUnit).order_by(BloodUnit.expiry_date))).scalars().all()
    )
    return _csv(
        ["Unit Number", "Component", "Blood Group", "Volume (ml)", "Collected", "Expiry", "Status"],
        [
            [u.unit_number, u.component_type.value, u.blood_group.value, u.volume_ml or "",
             u.collected_at.isoformat() if u.collected_at else "",
             u.expiry_date.isoformat() if u.expiry_date else "", u.status.value]
            for u in rows
        ],
    )


async def export_issue_register(db: AsyncSession) -> str:
    rows = (
        await db.execute(
            select(BloodTransfusion, BloodUnit.unit_number, BloodUnit.component_type, BloodUnit.blood_group)
            .join(BloodUnit, BloodTransfusion.unit_id == BloodUnit.id)
            .order_by(BloodTransfusion.transfusion_code)
        )
    ).all()
    return _csv(
        ["Transfusion Code", "Unit Number", "Component", "Group", "Status", "Issued At", "Charge (₹)"],
        [
            [txn.transfusion_code, unit_no, comp.value, grp.value, txn.status.value,
             txn.issued_at.isoformat() if txn.issued_at else "",
             f"{(txn.charge_paise or 0) / 100:.2f}"]
            for txn, unit_no, comp, grp in rows
        ],
    )


EXPORTS = {
    "donors": export_donor_register,
    "stock": export_stock_register,
    "issues": export_issue_register,
}

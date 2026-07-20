"""Operations dashboard service.

Data-access layer for the hospital admin portal:

- ``get_metrics()`` — KPI metric rows for a facility.
- ``get_alerts()`` — active AI-generated alerts for a facility.
- ``get_department_load()`` — per-department patient load percentages.
- ``get_platform_stats()`` — aggregate counts across all facilities
  (total patients, doctors, hospitals, specialties).
- ``get_facilities()`` — simple facility picker list.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.operations_metric import AIAlert, AlertLevel, DepartmentLoad, OperationsMetric
from app.models.specialty import Specialty


async def get_metrics(facility_id: UUID, db: AsyncSession) -> list[OperationsMetric]:
    return list(
        (
            await db.execute(
                select(OperationsMetric).where(OperationsMetric.hospital_id == facility_id)
            )
        ).scalars().all()
    )


async def get_alerts(facility_id: UUID, db: AsyncSession) -> list[AIAlert]:
    return list(
        (
            await db.execute(
                select(AIAlert)
                .where(AIAlert.hospital_id == facility_id, AIAlert.is_active.is_(True))
                .order_by(AIAlert.generated_at.desc())
            )
        ).scalars().all()
    )


async def get_department_load(facility_id: UUID, db: AsyncSession) -> list[DepartmentLoad]:
    return list(
        (
            await db.execute(
                select(DepartmentLoad)
                .where(DepartmentLoad.hospital_id == facility_id)
                .order_by(DepartmentLoad.department_name)
            )
        ).scalars().all()
    )


async def get_platform_stats(db: AsyncSession) -> dict[str, Any]:
    total_doctors = (await db.execute(select(func.count()).select_from(Doctor).where(Doctor.is_active.is_(True)))).scalar() or 0
    total_facilities = (await db.execute(select(func.count()).select_from(Hospital))).scalar() or 0
    total_specialties = (await db.execute(select(func.count()).select_from(Specialty))).scalar() or 0
    total_cities = (await db.execute(select(func.count(Hospital.city.distinct())))).scalar() or 0
    nabh = (await db.execute(select(func.count()).select_from(Hospital).where(Hospital.nabh_accredited.is_(True)))).scalar() or 0

    min_year = (await db.execute(select(func.min(Hospital.established_year)))).scalar() or 1995
    from datetime import date
    years = date.today().year - min_year

    return {
        "total_doctors": int(total_doctors),
        "total_facilities": int(total_facilities),
        "years_of_trust": int(years),
        "total_specialties": int(total_specialties),
        "total_cities": int(total_cities),
        "nabh_accredited": int(nabh),
    }


async def get_facilities(db: AsyncSession) -> list[Hospital]:
    return list(
        (await db.execute(select(Hospital).order_by(Hospital.city))).scalars().all()
    )


# ── Combined command-centre payload ──────────────────────────────────────────
#
# The frontend dashboard consumes one combined payload (metrics + alerts +
# department loads + cross-facility network band) in its own wire shape —
# see ``app/schemas/operations.py`` (DashboardMetric etc.). The mappers
# below translate ORM naming (``metric_type``/``trend_direction``/
# ``description``) to that contract.

_TREND_ARROWS = {"up": "↑", "down": "↓", "stable": "→"}


def _enum_value(value: object) -> str:
    """Enum columns may hydrate as enum members or plain strings."""
    return getattr(value, "value", str(value))


def _metric_wire(m: OperationsMetric) -> dict[str, Any]:
    trend = _enum_value(m.trend_direction)
    delta = float(m.trend_value or 0)
    total = float(m.value_total) if m.value_total is not None else None
    sub_label = (
        f"{float(m.value_current):g} / {total:g} {m.unit or ''}".rstrip()
        if total
        else None
    )
    return {
        "key": m.metric_type,
        "value_current": float(m.value_current),
        "value_total": total,
        "unit": m.unit,
        "trend": trend,
        "alert_level": _enum_value(m.alert_level),
        "delta_label": (
            f"{_TREND_ARROWS.get(trend, '→')} {abs(delta):g}% from yesterday"
            if delta
            else None
        ),
        "sub_label": sub_label,
        "status_label": m.ai_note,
    }


def _alert_wire(a: AIAlert) -> dict[str, Any]:
    return {
        "id": a.id,
        "title": a.title,
        "message": a.description,
        "severity": _enum_value(a.alert_level),
        "created_at": a.generated_at,
        "status": "resolved" if a.resolved_at else "new",
        "action_required": a.action_required,
        "resolved_at": a.resolved_at,
    }


async def _network_band(db: AsyncSession) -> list[dict[str, Any]]:
    """One tile per hospital: occupancy, ICU free, OPD queue, alert posture."""
    hospitals = await get_facilities(db)
    all_metrics = list((await db.execute(select(OperationsMetric))).scalars().all())
    metrics_by_hospital: dict[UUID, dict[str, OperationsMetric]] = {}
    for m in all_metrics:
        metrics_by_hospital.setdefault(m.hospital_id, {})[m.metric_type] = m

    critical_counts = dict(
        (
            await db.execute(
                select(AIAlert.hospital_id, func.count())
                .where(AIAlert.is_active.is_(True), AIAlert.alert_level == AlertLevel.critical)
                .group_by(AIAlert.hospital_id)
            )
        ).all()
    )

    band: list[dict[str, Any]] = []
    for h in hospitals:
        mm = metrics_by_hospital.get(h.id, {})
        beds = mm.get("bed_occupancy")
        occupancy = (
            round(float(beds.value_current) / float(beds.value_total) * 100)
            if beds and beds.value_total
            else 0
        )
        icu = mm.get("icu_availability") or mm.get("icu_occupancy")
        opd = mm.get("opd_queue") or mm.get("opd_today")
        critical_alerts = int(critical_counts.get(h.id, 0))
        levels = {_enum_value(m.alert_level) for m in mm.values()}
        status = (
            "critical"
            if critical_alerts or "critical" in levels
            else "warn" if "warn" in levels else "ok"
        )
        band.append(
            {
                "facility_id": h.id,
                "name": h.name_en,
                "city": h.city,
                "occupancy_pct": occupancy,
                "icu_free": (
                    int(round(float(icu.value_total) - float(icu.value_current)))
                    if icu and icu.value_total
                    else int(float(icu.value_current)) if icu else 0
                ),
                "opd_waiting": int(float(opd.value_current)) if opd else 0,
                "critical_alerts": critical_alerts,
                "status": status,
            }
        )
    return band


async def get_dashboard(facility_id: UUID, db: AsyncSession) -> dict[str, Any]:
    """Compose the combined command-centre payload for one facility."""
    metrics = await get_metrics(facility_id, db)
    alerts = await get_alerts(facility_id, db)
    loads = await get_department_load(facility_id, db)
    return {
        "facility_id": facility_id,
        "metrics": [_metric_wire(m) for m in metrics],
        "alerts": [_alert_wire(a) for a in alerts],
        "department_loads": [
            {
                "department_name": d.department_name,
                "load_percent": d.load_percent,
                "current_patients": d.current_patients,
                "average_wait_minutes": d.average_wait_minutes,
            }
            for d in loads
        ],
        "network": await _network_band(db),
    }

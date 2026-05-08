from __future__ import annotations

import pytest
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from decimal import Decimal


@pytest.fixture
async def hospital_with_metrics(db: AsyncSession, hospital):
    from app.models.operations_metric import AIAlert, AlertLevel, DepartmentLoad, OperationsMetric, TrendDirection

    db.add(OperationsMetric(
        hospital_id=hospital.id,
        metric_type="bed_occupancy",
        value_current=Decimal("75"),
        value_total=Decimal("100"),
        unit="%",
        trend_direction=TrendDirection.stable,
        trend_value=Decimal("0"),
        alert_level=AlertLevel.ok,
    ))
    db.add(OperationsMetric(
        hospital_id=hospital.id,
        metric_type="icu_occupancy",
        value_current=Decimal("60"),
        value_total=Decimal("100"),
        unit="%",
        trend_direction=TrendDirection.up,
        trend_value=Decimal("5"),
        alert_level=AlertLevel.warn,
    ))
    db.add(DepartmentLoad(
        hospital_id=hospital.id,
        department_name="Cardiology",
        load_percent=80,
    ))
    db.add(AIAlert(
        hospital_id=hospital.id,
        alert_level=AlertLevel.warn,
        title="High ICU load",
        description="ICU occupancy above 60%",
        is_active=True,
    ))
    await db.flush()
    return hospital


async def test_get_platform_stats(client: httpx.AsyncClient, doctor, hospital) -> None:
    r = await client.get("/api/operations/stats")
    assert r.status_code == 200
    body = r.json()
    assert "total_doctors" in body
    assert "total_facilities" in body
    assert "total_specialties" in body
    assert body["total_doctors"] >= 1
    assert body["total_facilities"] >= 1


async def test_get_facilities(client: httpx.AsyncClient, hospital) -> None:
    r = await client.get("/api/operations/facilities")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1
    f = body[0]
    assert "id" in f
    assert "name_en" in f
    assert "city" in f


async def test_get_metrics(
    client: httpx.AsyncClient, hospital_with_metrics
) -> None:
    r = await client.get(f"/api/operations/metrics?facility_id={hospital_with_metrics.id}")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) == 2
    m = body[0]
    assert "metric_type" in m
    assert "value_current" in m
    assert "alert_level" in m


async def test_get_alerts(
    client: httpx.AsyncClient, hospital_with_metrics
) -> None:
    r = await client.get(f"/api/operations/alerts?facility_id={hospital_with_metrics.id}")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1
    assert body[0]["is_active"] is True
    assert body[0]["title"] == "High ICU load"


async def test_get_department_load(
    client: httpx.AsyncClient, hospital_with_metrics
) -> None:
    r = await client.get(f"/api/operations/department-load?facility_id={hospital_with_metrics.id}")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1
    assert body[0]["department_name"] == "Cardiology"
    assert body[0]["load_percent"] == 80


async def test_specialties_list(client: httpx.AsyncClient, specialty) -> None:
    r = await client.get("/api/specialties")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1
    s = body[0]
    assert "slug" in s
    assert "name_en" in s
    assert "doctor_count" in s


async def test_hospitals_list(client: httpx.AsyncClient, hospital) -> None:
    r = await client.get("/api/hospitals")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1
    h = body[0]
    assert "slug" in h
    assert "city" in h
    assert "nabh_accredited" in h


async def test_hospital_by_slug(client: httpx.AsyncClient, hospital) -> None:
    r = await client.get(f"/api/hospitals/{hospital.slug}")
    assert r.status_code == 200
    body = r.json()
    assert body["slug"] == hospital.slug
    assert body["name_en"] == hospital.name_en

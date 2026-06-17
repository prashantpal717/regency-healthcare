"""HR programme — Payroll anomaly detection tests (AI-assisted, HITL-gated).

Covers the deterministic detection rules (net-pay swing vs prior month,
negative net, missing deductions), the advisory LLM summary (demo mode), the
acknowledge/dismiss HITL gate with its audit trail, re-scan replacement, and
the payroll role gate. Runs in demo AI mode so the summary is deterministic.
"""
from __future__ import annotations

import uuid

import httpx
import pytest
from jose import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.payroll_anomaly import AnomalyStatus, PayrollAnomaly
from app.services import payroll_anomaly_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


async def _hospital(db: AsyncSession):
    from app.models.hospital import Hospital

    h = Hospital(
        name_en="Pay Hospital", name_hi="x", slug=f"pay-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="9228052805",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2013,
    )
    db.add(h)
    await db.flush()
    return h.id


async def _employee(db: AsyncSession, hospital_id, name: str):
    from app.models.employee import Employee, EmployeeStatus, EmploymentType

    e = Employee(
        employee_code=f"PA-{uuid.uuid4().hex[:6]}", full_name=name, hospital_id=hospital_id,
        employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(e)
    await db.flush()
    return e


async def _run(db: AsyncSession, hospital_id, year: int, month: int):
    from app.models.payroll import PayrollRun

    r = PayrollRun(hospital_id=hospital_id, period_year=year, period_month=month)
    db.add(r)
    await db.flush()
    return r


async def _payslip(db: AsyncSession, run, emp, *, gross, deductions_total, net, deductions=None):
    from app.models.payroll import Payslip

    p = Payslip(
        payroll_run_id=run.id, employee_id=emp.id, employee_name=emp.full_name,
        period_month=run.period_month, period_year=run.period_year,
        gross_paise=gross, deductions_paise=deductions_total, net_paise=net,
        deductions=(
            deductions if deductions is not None
            else [{"code": "PF", "amount_paise": deductions_total}]
        ),
    )
    db.add(p)
    await db.flush()
    return p


@pytest.fixture
async def scenario(db: AsyncSession):
    """Feb baseline + March run with a swing, a negative net and missing deductions."""
    h = await _hospital(db)
    a = await _employee(db, h, "Asha (swing)")
    b = await _employee(db, h, "Bhanu (negative)")
    cc = await _employee(db, h, "Chetan (no deductions)")
    d = await _employee(db, h, "Divya (normal)")

    feb = await _run(db, h, 2026, 2)
    # ₹50k baseline net.
    await _payslip(db, feb, a, gross=6000000, deductions_total=1000000, net=5000000)

    mar = await _run(db, h, 2026, 3)
    await _payslip(db, mar, a, gross=9000000, deductions_total=1000000, net=8000000)  # +60% swing
    await _payslip(db, mar, b, gross=5000000, deductions_total=5000100, net=-100)     # negative net
    # Missing deductions.
    await _payslip(db, mar, cc, gross=4000000, deductions_total=0, net=4000000, deductions=[])
    await _payslip(db, mar, d, gross=6000000, deductions_total=1000000, net=5000000)  # normal
    return h, mar


async def test_scan_detects_expected_anomalies(db: AsyncSession, scenario) -> None:
    _, mar = scenario
    result = await svc.scan_run(db, mar.id, uuid.uuid4())

    assert result["scanned_payslips"] == 4
    types = {a["anomaly_type"] for a in result["anomalies"]}
    assert "net_pay_swing" in types
    assert "negative_net" in types
    assert "missing_deductions" in types
    # All findings start flagged, and the advisory summary is populated.
    assert all(a["status"] == "flagged" for a in result["anomalies"])
    assert result["summary"]
    assert result["severity_counts"]["high"] >= 2  # swing(+60%) + negative net


async def test_swing_detail_is_grounded(db: AsyncSession, scenario) -> None:
    _, mar = scenario
    result = await svc.scan_run(db, mar.id, uuid.uuid4())
    swing = next(a for a in result["anomalies"] if a["anomaly_type"] == "net_pay_swing")
    assert swing["detail"]["net_paise"] == 8000000
    assert swing["detail"]["previous_net_paise"] == 5000000
    assert round(swing["detail"]["pct_change"], 2) == 0.60
    assert swing["severity"] == "high"


async def test_acknowledge_and_dismiss_hitl_audited(db: AsyncSession, scenario) -> None:
    _, mar = scenario
    result = await svc.scan_run(db, mar.id, uuid.uuid4())
    ids = [a["id"] for a in result["anomalies"]]

    ack = await svc.decide_anomaly(db, ids[0], "acknowledge", uuid.uuid4())
    assert ack["status"] == "acknowledged"
    dis = await svc.decide_anomaly(db, ids[1], "dismiss", uuid.uuid4())
    assert dis["status"] == "dismissed"

    # Deciding again on a non-flagged anomaly is rejected.
    with pytest.raises(ValueError, match="not awaiting"):
        await svc.decide_anomaly(db, ids[0], "dismiss", uuid.uuid4())

    actions = {
        a.action for a in (await db.execute(select(AuditLog))).scalars().all()
    }
    assert "payroll.anomaly_scan" in actions
    assert "payroll.anomaly_acknowledge" in actions
    assert "payroll.anomaly_dismiss" in actions


async def test_rescan_replaces_prior_findings(db: AsyncSession, scenario) -> None:
    _, mar = scenario
    first = await svc.scan_run(db, mar.id, uuid.uuid4())
    # Acknowledge one, then re-scan → findings are rebuilt fresh (all flagged).
    await svc.decide_anomaly(db, first["anomalies"][0]["id"], "acknowledge", uuid.uuid4())
    second = await svc.scan_run(db, mar.id, uuid.uuid4())

    total = (await db.execute(
        select(func.count()).select_from(PayrollAnomaly).where(
            PayrollAnomaly.payroll_run_id == mar.id
        )
    )).scalar()
    assert total == second["flagged"]
    assert all(a["status"] == AnomalyStatus.flagged.value for a in second["anomalies"])


async def test_endpoints_require_payroll_role(client: httpx.AsyncClient, scenario) -> None:
    _, mar = scenario
    r = await client.post(
        f"/api/hr/payroll/runs/{mar.id}/anomalies/scan", json={}, headers=_auth("patient")
    )
    assert r.status_code == 403
    ok = await client.post(
        f"/api/hr/payroll/runs/{mar.id}/anomalies/scan", json={}, headers=_auth("payroll_admin")
    )
    assert ok.status_code == 200
    assert ok.json()["flagged"] >= 3
    lst = await client.get(
        f"/api/hr/payroll/runs/{mar.id}/anomalies", headers=_auth("payroll_admin")
    )
    assert lst.status_code == 200
    assert len(lst.json()) >= 3

"""Payroll anomaly detection — statistical + AI-assisted, HITL-gated.

Scans a payroll run's payslips for irregularities and raises
:class:`~app.models.payroll_anomaly.PayrollAnomaly` findings. Detection is
deterministic (reliable, offline) — net-pay swing vs the employee's previous
month, statistical peer outliers, negative net, and missing/oversized
deductions. An LLM adds an advisory *run summary* (via
:func:`app.ai.get_llm_client`, so it works offline in demo mode).

Human-in-the-loop (root ``CLAUDE.md`` rule #2, "all HITL + audited")
--------------------------------------------------------------------
Findings are **never auto-actioned**: each is created ``flagged`` and a payroll
admin must acknowledge or dismiss it. Nothing here mutates a payslip — anomalies
only annotate the run for review. A re-scan replaces prior findings for the run.
Every scan and decision writes an append-only :class:`AuditLog` row.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` for the router; the LLM
is reached only through ``get_llm_client`` (services ``CLAUDE.md`` invariants
#1/#3).
"""

from __future__ import annotations

import statistics
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.models.audit_log import AuditLog
from app.models.payroll import PayrollRun, Payslip
from app.models.payroll_anomaly import (
    AnomalySeverity,
    AnomalyStatus,
    AnomalyType,
    PayrollAnomaly,
)

# Detection thresholds (illustrative — tune against real payroll history).
SWING_PCT = 0.30          # net-pay change vs prior month that flags
SWING_HIGH_PCT = 0.60     # …and above which it is "high" severity
OUTLIER_Z = 2.5           # net z-score vs run peers that flags
OUTLIER_MIN_PEERS = 4     # need enough payslips for a meaningful z-score
HIGH_DEDUCTION_RATIO = 0.60  # deductions / gross that flags


def _audit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(), user_id=user_id, action=action,
            resource_type="payroll_anomaly", resource_id=resource_id, metadata_=metadata or {},
        )
    )


def _period_key(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def _info(a: PayrollAnomaly) -> dict[str, Any]:
    return {
        "id": a.id,
        "payroll_run_id": a.payroll_run_id,
        "payslip_id": a.payslip_id,
        "employee_id": a.employee_id,
        "employee_name": a.employee_name,
        "anomaly_type": a.anomaly_type.value,
        "severity": a.severity.value,
        "score": round(a.score, 3),
        "detail": a.detail,
        "status": a.status.value,
        "reviewed_at": a.reviewed_at,
    }


async def _previous_net(
    db: AsyncSession, employee_id: uuid.UUID, before_key: int
) -> tuple[int, str] | None:
    """The employee's most recent payslip net (paise) strictly before this run."""
    rows = (
        await db.execute(
            select(Payslip).where(Payslip.employee_id == employee_id)
        )
    ).scalars().all()
    best: Payslip | None = None
    best_key = -1
    for p in rows:
        key = _period_key(p.period_year, p.period_month)
        if key < before_key and key > best_key:
            best, best_key = p, key
    if best is None:
        return None
    return best.net_paise, f"{best.period_year:04d}-{best.period_month:02d}"


def _detect(
    slip: Payslip, *, previous: tuple[int, str] | None, peer_mean: float, peer_std: float,
    period: str,
) -> list[tuple[AnomalyType, AnomalySeverity, float, dict[str, Any]]]:
    """Pure rule evaluation for one payslip → list of (type, severity, score, detail)."""
    out: list[tuple[AnomalyType, AnomalySeverity, float, dict[str, Any]]] = []
    net = slip.net_paise
    gross = slip.gross_paise

    # 1) Negative net.
    if net < 0:
        out.append((AnomalyType.negative_net, AnomalySeverity.high, abs(net),
                    {"net_paise": net, "period": period}))

    # 2) Net-pay swing vs the employee's previous month.
    if previous is not None:
        prev_net, prev_period = previous
        denom = max(abs(prev_net), 1)
        pct = (net - prev_net) / denom
        if abs(pct) >= SWING_PCT:
            sev = AnomalySeverity.high if abs(pct) >= SWING_HIGH_PCT else AnomalySeverity.medium
            out.append((AnomalyType.net_pay_swing, sev, abs(pct), {
                "net_paise": net, "previous_net_paise": prev_net, "pct_change": round(pct, 4),
                "period": period, "previous_period": prev_period,
            }))

    # 3) Statistical peer outlier within the run.
    if peer_std > 0:
        z = (net - peer_mean) / peer_std
        if abs(z) >= OUTLIER_Z:
            sev = AnomalySeverity.medium if abs(z) >= 3.5 else AnomalySeverity.low
            out.append((AnomalyType.net_pay_outlier, sev, abs(z), {
                "net_paise": net, "peer_mean_paise": round(peer_mean), "z_score": round(z, 2),
                "period": period,
            }))

    # 4) Missing deductions on a paid payslip.
    if gross > 0 and not (slip.deductions or []):
        out.append((AnomalyType.missing_deductions, AnomalySeverity.medium, 1.0,
                    {"gross_paise": gross, "period": period}))

    # 5) Deductions dominate gross.
    if gross > 0:
        ratio = slip.deductions_paise / gross
        if ratio >= HIGH_DEDUCTION_RATIO:
            out.append((AnomalyType.high_deduction_ratio, AnomalySeverity.medium, ratio, {
                "gross_paise": gross, "deductions_paise": slip.deductions_paise,
                "ratio": round(ratio, 4), "period": period,
            }))
    return out


async def _run_summary(anomalies: list[PayrollAnomaly], *, period: str, language: str) -> str:
    """One-paragraph advisory summary of the findings (LLM, offline-capable)."""
    by_sev = {s.value: 0 for s in AnomalySeverity}
    for a in anomalies:
        by_sev[a.severity.value] += 1
    facts = {
        "period": period,
        "total": len(anomalies),
        "by_severity": by_sev,
        "types": sorted({a.anomaly_type.value for a in anomalies}),
    }
    if not anomalies:
        return ""
    client = get_llm_client()
    system = (
        "You are a payroll controls assistant. Given a JSON summary of detected "
        "payroll anomalies for a monthly run, write ONE short paragraph (max 3 "
        "sentences) advising the payroll admin what to review first. Be specific "
        "about severity counts. Do not invent numbers beyond the JSON."
    )
    lang_name = "Hindi" if language == "hi" else "English"
    return (await client.complete(
        system=f"{system}\nRespond in {lang_name}.",
        messages=[{"role": "user", "content": str(facts)}],
        intent="payroll_anomaly",
        anomaly_facts=facts,
        temperature=0.2,
        max_tokens=300,
    )).strip()


async def scan_run(
    db: AsyncSession, run_id: uuid.UUID, actor_id: uuid.UUID | None, *, language: str = "en"
) -> dict[str, Any]:
    """Detect anomalies across a run's payslips and stage them for review.

    Re-scanning replaces any prior findings for the run. Returns the flagged
    anomalies plus an advisory LLM summary.

    Raises:
        LookupError: run not found.
    """
    run = await db.get(PayrollRun, run_id)
    if run is None:
        raise LookupError("Payroll run not found")

    payslips = (
        await db.execute(select(Payslip).where(Payslip.payroll_run_id == run_id))
    ).scalars().all()
    period = f"{run.period_year:04d}-{run.period_month:02d}"
    run_key = _period_key(run.period_year, run.period_month)

    # Re-scan replaces prior findings for this run (idempotent).
    existing = (
        await db.execute(select(PayrollAnomaly).where(PayrollAnomaly.payroll_run_id == run_id))
    ).scalars().all()
    for a in existing:
        await db.delete(a)

    # Peer stats over paid payslips (gross > 0) for the z-score rule.
    nets = [p.net_paise for p in payslips if p.gross_paise > 0]
    peer_mean = statistics.fmean(nets) if nets else 0.0
    peer_std = statistics.pstdev(nets) if len(nets) > 1 else 0.0

    created: list[PayrollAnomaly] = []
    for slip in payslips:
        previous = await _previous_net(db, slip.employee_id, run_key)
        for atype, sev, score, detail in _detect(
            slip, previous=previous, peer_mean=peer_mean, peer_std=peer_std, period=period
        ):
            anomaly = PayrollAnomaly(
                payroll_run_id=run_id, payslip_id=slip.id, employee_id=slip.employee_id,
                employee_name=slip.employee_name, anomaly_type=atype, severity=sev,
                score=score, detail=detail,
            )
            db.add(anomaly)
            created.append(anomaly)

    await db.flush()
    _audit(db, user_id=actor_id, action="payroll.anomaly_scan", resource_id=run_id,
           metadata={"period": period, "flagged": len(created)})
    await db.commit()

    summary = await _run_summary(created, period=period, language=language)
    severity_counts = {s.value: sum(1 for a in created if a.severity == s) for s in AnomalySeverity}
    return {
        "run_id": run_id,
        "period": period,
        "scanned_payslips": len(payslips),
        "flagged": len(created),
        "severity_counts": severity_counts,
        "summary": summary,
        "anomalies": [_info(a) for a in created],
    }


async def list_anomalies(
    db: AsyncSession, *, run_id: uuid.UUID | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    q = select(PayrollAnomaly)
    if run_id:
        q = q.where(PayrollAnomaly.payroll_run_id == run_id)
    if status:
        try:
            q = q.where(PayrollAnomaly.status == AnomalyStatus(status))
        except ValueError as exc:
            raise ValueError(f"Invalid status: {status!r}") from exc
    q = q.order_by(PayrollAnomaly.score.desc())
    rows = (await db.execute(q)).scalars().all()
    return [_info(a) for a in rows]


async def decide_anomaly(
    db: AsyncSession, anomaly_id: uuid.UUID, action: str, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Acknowledge or dismiss a flagged anomaly (the HITL gate).

    Raises:
        LookupError: anomaly not found.
        ValueError: not flagged, or an invalid action.
    """
    anomaly = await db.get(PayrollAnomaly, anomaly_id)
    if anomaly is None:
        raise LookupError("Anomaly not found")
    if anomaly.status != AnomalyStatus.flagged:
        raise ValueError(f"Anomaly is {anomaly.status.value}, not awaiting a decision")

    act = action.strip().lower()
    if act == "acknowledge":
        anomaly.status = AnomalyStatus.acknowledged
    elif act == "dismiss":
        anomaly.status = AnomalyStatus.dismissed
    else:
        raise ValueError(f"Invalid action: {action!r} (expected 'acknowledge' or 'dismiss')")

    anomaly.reviewed_by = actor_id
    anomaly.reviewed_at = datetime.now(timezone.utc)
    await db.flush()
    _audit(db, user_id=actor_id, action=f"payroll.anomaly_{act}", resource_id=anomaly.id,
           metadata={"type": anomaly.anomaly_type.value})
    await db.commit()
    return _info(anomaly)

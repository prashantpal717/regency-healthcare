"""QC service — control materials, runs, and Levey-Jennings data (L3-A).

Records a control measurement, computes its z-score against the material's
target mean/SD, evaluates the Westgard multirule over recent history (pure,
deterministic — see :mod:`app.services.lab_westgard`), and persists the
outcome. Also serves the Levey-Jennings chart payload (points + ±1/2/3 SD
bands) and a QC status roll-up for the dashboard.

Conventions: vendor-agnostic; raises ``ValueError``/``LookupError`` for the
router; owns its transaction; audit rows log UUIDs only.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.lab_qc import QcMaterial, QcRun, QcStatus
from app.models.test_catalog import TestCatalog
from app.services import lab_westgard

log = structlog.get_logger()

# How many prior runs feed the multirule (10-x needs ten).
_HISTORY_WINDOW = 12

_STATUS_MAP = {
    lab_westgard.PASS: QcStatus.pass_,
    lab_westgard.WARNING: QcStatus.warning,
    lab_westgard.FAIL: QcStatus.fail,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def list_materials(
    db: AsyncSession, *, hospital_id: UUID | None = None
) -> list[dict[str, Any]]:
    """Active control materials with their latest QC status."""
    stmt = (
        select(QcMaterial, TestCatalog.name_en)
        .outerjoin(TestCatalog, QcMaterial.test_id == TestCatalog.id)
        .where(QcMaterial.is_active.is_(True))
    )
    if hospital_id:
        stmt = stmt.where(QcMaterial.hospital_id == hospital_id)
    stmt = stmt.order_by(TestCatalog.name_en.asc(), QcMaterial.level.asc())
    rows = (await db.execute(stmt)).all()

    out = []
    for mat, test_name in rows:
        latest = (
            await db.execute(
                select(QcRun.status, QcRun.run_at)
                .where(QcRun.material_id == mat.id)
                .order_by(QcRun.run_at.desc())
                .limit(1)
            )
        ).first()
        out.append({
            "id": mat.id,
            "name": mat.name,
            "level": mat.level,
            "test_id": mat.test_id,
            "test_name": test_name,
            "lot_number": mat.lot_number,
            "target_mean": mat.target_mean,
            "target_sd": mat.target_sd,
            "unit": mat.unit,
            "latest_status": latest[0].value if latest else None,
            "latest_run_at": latest[1] if latest else None,
        })
    return out


async def record_run(
    db: AsyncSession,
    *,
    material_id: UUID,
    measured_value: float,
    run_by: UUID | None = None,
    comment: str | None = None,
) -> dict[str, Any]:
    """Record a QC measurement; compute z-score + Westgard outcome.

    Raises:
        LookupError: material not found.
        ValueError: material SD is non-positive (can't compute z).
    """
    mat = (
        await db.execute(select(QcMaterial).where(QcMaterial.id == material_id))
    ).scalar_one_or_none()
    if mat is None:
        raise LookupError("QC material not found")
    if mat.target_sd <= 0:
        raise ValueError("Control material SD must be positive.")

    z = (measured_value - mat.target_mean) / mat.target_sd

    # Prior z-scores (oldest→newest), then append this run for evaluation.
    prior = (
        await db.execute(
            select(QcRun.z_score)
            .where(QcRun.material_id == material_id)
            .order_by(QcRun.run_at.desc())
            .limit(_HISTORY_WINDOW)
        )
    ).scalars().all()
    history = list(reversed(prior)) + [z]
    status_str, flags = lab_westgard.evaluate(history)
    status = _STATUS_MAP[status_str]

    run = QcRun(
        id=uuid.uuid4(),
        material_id=material_id,
        measured_value=measured_value,
        z_score=round(z, 3),
        status=status,
        westgard_flags=flags,
        run_by=run_by,
        run_at=_now(),
        comment=comment,
    )
    db.add(run)
    db.add(AuditLog(
        id=uuid.uuid4(),
        user_id=run_by,
        action="lab.qc.run",
        resource_type="qc_run",
        resource_id=run.id,
        metadata_={"material_id": str(material_id), "status": status.value, "flags": flags},
    ))
    await db.commit()
    log.info(
        "lab_qc_run", material_id=str(material_id), status=status.value, flags=flags
    )
    return {
        "id": run.id,
        "material_id": material_id,
        "measured_value": measured_value,
        "z_score": run.z_score,
        "status": status.value,
        "westgard_flags": flags,
        "run_at": run.run_at,
    }


async def levey_jennings(
    db: AsyncSession, *, material_id: UUID, limit: int = 40
) -> dict[str, Any]:
    """Chart payload: target mean + SD bands + the recent run series.

    Raises:
        LookupError: material not found.
    """
    mat = (
        await db.execute(select(QcMaterial).where(QcMaterial.id == material_id))
    ).scalar_one_or_none()
    if mat is None:
        raise LookupError("QC material not found")

    runs = (
        await db.execute(
            select(QcRun)
            .where(QcRun.material_id == material_id)
            .order_by(QcRun.run_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    points = [
        {
            "run_at": r.run_at,
            "value": r.measured_value,
            "z_score": r.z_score,
            "status": r.status.value,
            "westgard_flags": list(r.westgard_flags or []),
        }
        for r in reversed(runs)  # oldest → newest for the x-axis
    ]
    return {
        "material_id": mat.id,
        "name": mat.name,
        "level": mat.level,
        "unit": mat.unit,
        "target_mean": mat.target_mean,
        "target_sd": mat.target_sd,
        "points": points,
    }

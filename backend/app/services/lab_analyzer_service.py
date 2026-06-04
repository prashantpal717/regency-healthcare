"""Lab analyzer service — HL7/ASTM ingest + offline simulator (L2-A).

Production analyzers stream results over HL7 or ASTM; this service is the
single ingest path for both, plus a deterministic **simulator** so the
demo runs with no hardware (mirroring the LLM ``DemoClient`` fallback).

Flow: parse the raw message → match the barcode to a specimen → order →
group the readings onto the order's *received* items → reuse
:func:`lab_result_service.enter_results` to flag + persist them. Every
message lands an :class:`AnalyzerResult` audit row regardless of outcome.

Readings are normalized to ``[{"code": <loinc-or-test-code>, "value":
float}]``; matching prefers the analyte's LOINC code, falling back to its
catalogue code.

Conventions: vendor-agnostic; raises ``ValueError``/``LookupError`` for the
router; owns its transaction.
"""

from __future__ import annotations

import uuid
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lab_analyzer import (
    AnalyzerProtocol,
    AnalyzerResult,
    AnalyzerResultStatus,
)
from app.models.lab_order import LabOrder, LabOrderItem, LabOrderItemStatus
from app.models.lab_specimen import LabSpecimen, SpecimenStatus
from app.models.patient import Patient
from app.models.test_catalog import TestCatalog
from app.services import lab_reference, lab_result_service

log = structlog.get_logger()


# ── Protocol drivers (minimal, functional parsers) ──────────────────────────


def parse_hl7(text: str) -> list[dict[str, Any]]:
    """Extract numeric OBX readings from an HL7 v2 message.

    Looks at ``OBX`` segments: OBX-3 carries the test id (``718-7^Hb^LN``
    → ``718-7``), OBX-5 the value. Non-numeric values are skipped.
    """
    readings: list[dict[str, Any]] = []
    for line in text.replace("\r", "\n").split("\n"):
        fields = line.split("|")
        if not fields or fields[0].strip() != "OBX":
            continue
        if len(fields) < 6:
            continue
        code = fields[3].split("^")[0].strip()
        value = fields[5].strip()
        try:
            readings.append({"code": code, "value": float(value)})
        except (TypeError, ValueError):
            continue
    return readings


def parse_astm(text: str) -> list[dict[str, Any]]:
    """Extract numeric result (``R``) records from an ASTM E1394 message.

    R record: ``R|1|^^^718-7|14.2|g/dL|...`` — field 2 holds the test id
    (last ``^`` component), field 3 the value.
    """
    readings: list[dict[str, Any]] = []
    for line in text.replace("\r", "\n").split("\n"):
        fields = line.split("|")
        if len(fields) < 4:
            continue
        # Record type may be "R" or sequence-prefixed like "1R".
        rtype = fields[0].strip().lstrip("0123456789")
        if rtype != "R":
            continue
        code = fields[2].split("^")[-1].strip()
        value = fields[3].strip()
        try:
            readings.append({"code": code, "value": float(value)})
        except (TypeError, ValueError):
            continue
    return readings


def _parse(protocol: AnalyzerProtocol, raw: Any) -> list[dict[str, Any]]:
    text = raw if isinstance(raw, str) else ""
    if protocol == AnalyzerProtocol.hl7:
        return parse_hl7(text)
    if protocol == AnalyzerProtocol.astm:
        return parse_astm(text)
    return []


# ── Ingest ──────────────────────────────────────────────────────────────────


async def ingest(
    db: AsyncSession,
    *,
    barcode: str,
    protocol: str = "simulator",
    raw: Any = None,
    readings: list[dict[str, Any]] | None = None,
    analyzer_name: str | None = None,
    autoverify: bool = False,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Ingest one analyzer message: parse → match barcode → populate results.

    Returns a summary ``{analyzer_result_id, status, result_count,
    matched_order_id, report_ids}``. Always records an AnalyzerResult row.
    """
    barcode = (barcode or "").strip()
    try:
        proto = AnalyzerProtocol(protocol)
    except ValueError as exc:
        raise ValueError(f"Unknown protocol '{protocol}'.") from exc

    if readings is None:
        readings = _parse(proto, raw)

    rec = AnalyzerResult(
        id=uuid.uuid4(),
        barcode=barcode,
        protocol=proto,
        analyzer_name=analyzer_name,
        raw_payload=raw if isinstance(raw, dict) else {"raw": raw, "readings": readings},
        status=AnalyzerResultStatus.pending,
    )
    db.add(rec)

    if not barcode:
        rec.status = AnalyzerResultStatus.error
        rec.message = "Missing barcode"
        await db.commit()
        return _summary(rec, None, [])

    spec = (
        await db.execute(select(LabSpecimen).where(LabSpecimen.barcode == barcode))
    ).scalar_one_or_none()
    if spec is None:
        rec.status = AnalyzerResultStatus.unmatched
        rec.message = f"No specimen for barcode '{barcode}'"
        await db.commit()
        return _summary(rec, None, [])

    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == spec.order_id))
    ).scalar_one()
    rec.matched_order_id = order.id

    received_items = (
        await db.execute(
            select(LabOrderItem).where(
                LabOrderItem.order_id == order.id,
                LabOrderItem.status == LabOrderItemStatus.received,
            )
        )
    ).scalars().all()

    by_code: dict[str, float] = {}
    for r in readings:
        by_code[str(r["code"]).strip()] = float(r["value"])

    # Persist the landing row before result entry (which commits) so the
    # matched_order_id / status survive even if a later item errors.
    await db.flush()

    applied = 0
    report_ids: list[str] = []
    for item in received_items:
        test = (
            await db.execute(select(TestCatalog).where(TestCatalog.id == item.test_id))
        ).scalar_one()
        analytes = await lab_result_service._analytes_for_test(db, test)
        results: list[dict[str, Any]] = []
        for a in analytes:
            value = None
            if a.loinc_code and a.loinc_code in by_code:
                value = by_code[a.loinc_code]
            elif a.code in by_code:
                value = by_code[a.code]
            if value is not None:
                results.append({"test_id": a.id, "value": value})
        if not results:
            continue
        report = await lab_result_service.enter_results(
            db, order_item_id=item.id, results=results, user_id=user_id
        )
        report_ids.append(str(report["id"]))
        applied += len(results)
        if autoverify:
            await lab_result_service.autoverify_report(
                db, report_id=UUID(str(report["id"])), user_id=user_id
            )

    # Re-load the landing row (enter_results committed mid-loop, expiring it).
    rec = (
        await db.execute(select(AnalyzerResult).where(AnalyzerResult.id == rec.id))
    ).scalar_one()
    rec.result_count = applied
    rec.status = (
        AnalyzerResultStatus.matched if applied > 0 else AnalyzerResultStatus.unmatched
    )
    if applied == 0:
        rec.message = "No readings matched a received test on this order"
    await db.commit()
    log.info(
        "analyzer_ingested",
        barcode=barcode,
        protocol=proto.value,
        applied=applied,
        order_id=str(order.id),
    )
    return _summary(rec, order.id, report_ids)


def _summary(rec: AnalyzerResult, order_id: UUID | None, report_ids: list[str]) -> dict[str, Any]:
    return {
        "analyzer_result_id": rec.id,
        "status": rec.status.value,
        "result_count": rec.result_count,
        "matched_order_id": order_id,
        "report_ids": report_ids,
        "message": rec.message,
    }


# ── Simulator (offline demo) ────────────────────────────────────────────────


def _simulate_value(
    analyte: TestCatalog, mode: str, *, sex: str = "A", age: int | None = None
) -> float | None:
    """Deterministic plausible value for one analyte in the given mode.

    Ranges are resolved for the patient's sex/age so sex-specific analytes
    (e.g. haemoglobin) still get a value.
    """
    low, high = lab_reference.resolve_range(analyte.reference_ranges, age=age, sex=sex)
    if mode == "critical":
        if analyte.critical_high is not None:
            return round(analyte.critical_high + 1, 2)
        if analyte.critical_low is not None:
            return round(max(0.0, analyte.critical_low - 1), 2)
        if high is not None:
            return round(high * 2, 2)
        return None
    if mode == "abnormal":
        if high is not None:
            return round(high * 1.2, 2)
        if low is not None:
            return round(low * 0.5, 2)
        return None
    # normal
    if low is not None and high is not None:
        return round((low + high) / 2, 2)
    if high is not None:
        return round(high * 0.8, 2)
    if low is not None:
        return round(low * 1.2, 2)
    return None  # qualitative analyte — simulator skips it


async def simulate_order(
    db: AsyncSession,
    *,
    order_id: UUID,
    mode: str = "normal",
    autoverify: bool = False,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Generate plausible analyzer readings for an order and feed ingest.

    Raises:
        LookupError: order not found.
        ValueError: order has no accessioned specimen, or bad mode.
    """
    if mode not in ("normal", "abnormal", "critical"):
        raise ValueError("mode must be normal | abnormal | critical.")

    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == order_id))
    ).scalar_one_or_none()
    if order is None:
        raise LookupError("Lab order not found")

    spec = (
        await db.execute(
            select(LabSpecimen)
            .where(
                LabSpecimen.order_id == order_id,
                LabSpecimen.status == SpecimenStatus.received,
            )
            .order_by(LabSpecimen.received_at.desc())
        )
    ).scalars().first()
    if spec is None:
        raise ValueError("Order has no accessioned specimen to run on the analyzer.")

    # Resolve patient sex/age so sex-specific analytes get a value.
    patient = (
        await db.execute(select(Patient).where(Patient.id == order.patient_id))
    ).scalar_one_or_none()
    sex = lab_reference.sex_code(patient.gender.value if patient and patient.gender else None)
    age = lab_reference.age_years(patient.date_of_birth if patient else None)

    received_items = (
        await db.execute(
            select(LabOrderItem).where(
                LabOrderItem.order_id == order_id,
                LabOrderItem.status == LabOrderItemStatus.received,
            )
        )
    ).scalars().all()

    readings: list[dict[str, Any]] = []
    for item in received_items:
        test = (
            await db.execute(select(TestCatalog).where(TestCatalog.id == item.test_id))
        ).scalar_one()
        for a in await lab_result_service._analytes_for_test(db, test):
            value = _simulate_value(a, mode, sex=sex, age=age)
            if value is None:
                continue
            readings.append({"code": a.loinc_code or a.code, "value": value})

    if not readings:
        raise ValueError("No quantitative analytes to simulate for this order.")

    return await ingest(
        db,
        barcode=spec.barcode,
        protocol="simulator",
        raw={"mode": mode, "readings": readings},
        readings=readings,
        analyzer_name="SIM-ANALYZER",
        autoverify=autoverify,
        user_id=user_id,
    )

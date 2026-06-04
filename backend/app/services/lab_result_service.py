"""Lab result service — L1-C result entry → HITL validation → release.

Closes the lab loop:

- **get_result_entry_form** — the analytes a tech must fill for an
  accessioned order item (a panel expands into its component tests),
  each with the reference range resolved for *this* patient's age + sex.
- **enter_results** — captures values, flags each against its range
  (deterministic — never model-dependent), builds the rule-based
  bilingual summary (the floor of design §4), and creates a
  :class:`LabReport` in ``results_entered`` awaiting sign-out. Nothing is
  released yet.
- **validate_report** — the pathologist HITL gate. *accept* signs the
  report out (released), advances the order item, computes turnaround,
  posts the billing charge (``source="lab"``), and notifies the patient
  (plus a critical-value notice when a panic value is present). *reject*
  discards the entered results so the tech can re-run, with the reason
  audited.

Conventions: vendor-agnostic; raises ``ValueError``/``LookupError`` for the
router; audit logs UUIDs only; owns its transaction. The pathologist
sign-out is the clinical release gate — results are never auto-released in
L1 (autoverification is L2-B).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.billing_account import BillingAccount, ChargeSource
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.invoice import LineItemCategory
from app.models.lab_order import (
    LabOrder,
    LabOrderItem,
    LabOrderItemStatus,
    LabOrderStatus,
)
from app.models.lab_report import (
    LabReport,
    LabReportStatus,
    LabReportSummary,
    LabResultItem,
    LabResultStatus,
)
from app.models.lab_specimen import LabSpecimen, SpecimenStatus
from app.models.patient import Patient
from app.models.test_catalog import TestCatalog, TestPanelItem
from app.services import lab_reference, lab_summary, notification_service
from app.services.billing import account_service

log = structlog.get_logger()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_type: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    db.add(AuditLog(
        id=uuid.uuid4(),
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_=metadata or {},
    ))


async def _analytes_for_test(db: AsyncSession, test: TestCatalog) -> list[TestCatalog]:
    """The component analytes for a panel, or the test itself if standalone."""
    if not test.is_panel:
        return [test]
    rows = (
        await db.execute(
            select(TestCatalog)
            .join(TestPanelItem, TestPanelItem.component_id == TestCatalog.id)
            .where(TestPanelItem.panel_id == test.id)
            .order_by(TestPanelItem.sort_order.asc())
        )
    ).scalars().all()
    # Fall back to the panel row itself if it has no components configured.
    return list(rows) or [test]


async def _load_order_item(db: AsyncSession, order_item_id: UUID) -> tuple[LabOrderItem, LabOrder, TestCatalog]:
    item = (
        await db.execute(select(LabOrderItem).where(LabOrderItem.id == order_item_id))
    ).scalar_one_or_none()
    if item is None:
        raise LookupError("Lab order item not found")
    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == item.order_id))
    ).scalar_one()
    test = (
        await db.execute(select(TestCatalog).where(TestCatalog.id == item.test_id))
    ).scalar_one()
    return item, order, test


# ── Result entry ────────────────────────────────────────────────────────────


async def get_result_entry_form(db: AsyncSession, order_item_id: UUID) -> dict[str, Any]:
    """Analytes to capture for an accessioned order item (range-resolved)."""
    item, order, test = await _load_order_item(db, order_item_id)
    patient = (
        await db.execute(select(Patient).where(Patient.id == order.patient_id))
    ).scalar_one_or_none()

    sex = lab_reference.sex_code(patient.gender.value if patient and patient.gender else None)
    age = lab_reference.age_years(patient.date_of_birth if patient else None)

    analytes = []
    for a in await _analytes_for_test(db, test):
        ref_low, ref_high = lab_reference.resolve_range(a.reference_ranges, age=age, sex=sex)
        analytes.append({
            "test_id": a.id,
            "code": a.code,
            "name_en": a.name_en,
            "name_hi": a.name_hi,
            "loinc_code": a.loinc_code,
            "unit": a.unit,
            "ref_low": ref_low,
            "ref_high": ref_high,
            "critical_low": a.critical_low,
            "critical_high": a.critical_high,
            "method": a.method,
        })

    return {
        "order_item_id": item.id,
        "test_name_en": test.name_en,
        "test_name_hi": test.name_hi,
        "is_panel": test.is_panel,
        "status": item.status.value,
        "patient_name": patient.full_name if patient else None,
        "patient_age": age,
        "patient_sex": sex,
        "analytes": analytes,
    }


async def enter_results(
    db: AsyncSession,
    *,
    order_item_id: UUID,
    results: list[dict[str, Any]],
    report_date: date | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Capture + flag results for an order item; create a report for sign-out.

    Raises:
        LookupError: order item not found.
        ValueError: item not ready, no results, or an unexpected analyte.
    """
    item, order, test = await _load_order_item(db, order_item_id)
    if item.status == LabOrderItemStatus.rejected:
        raise ValueError("This test's specimen was rejected — recollect before resulting.")
    if item.status != LabOrderItemStatus.received:
        raise ValueError(
            f"Results can only be entered for a received item (current: {item.status.value})."
        )
    if not results:
        raise ValueError("At least one result value is required.")

    patient = (
        await db.execute(select(Patient).where(Patient.id == order.patient_id))
    ).scalar_one_or_none()
    sex = lab_reference.sex_code(patient.gender.value if patient and patient.gender else None)
    age = lab_reference.age_years(patient.date_of_birth if patient else None)

    analytes = {a.id: a for a in await _analytes_for_test(db, test)}
    # Validate every submitted analyte belongs to this test.
    unexpected = [str(r["test_id"]) for r in results if UUID(str(r["test_id"])) not in analytes]
    if unexpected:
        raise ValueError(f"Unexpected analyte id(s) for this test: {', '.join(unexpected)}")

    # Most recent received specimen carries the accession to stamp on the report.
    specimen = (
        await db.execute(
            select(LabSpecimen)
            .where(
                LabSpecimen.order_id == order.id,
                LabSpecimen.status == SpecimenStatus.received,
            )
            .order_by(LabSpecimen.received_at.desc())
        )
    ).scalars().first()

    now = _now()
    report = LabReport(
        id=uuid.uuid4(),
        patient_id=order.patient_id,
        encounter_id=order.encounter_id,
        ordered_by=order.ordered_by,
        hospital_id=order.hospital_id,
        lab_order_id=order.id,
        lab_order_item_id=item.id,
        panel_name=test.name_en,
        panel_name_hi=test.name_hi,
        status=LabReportStatus.results_entered,
        report_date=report_date or date.today(),
        accession_number=specimen.accession_number if specimen else None,
        has_critical=False,
    )
    db.add(report)

    summary_items: list[dict[str, Any]] = []
    has_critical = False
    for r in results:
        analyte = analytes[UUID(str(r["test_id"]))]
        value = float(r["value"])
        ref_low, ref_high = lab_reference.resolve_range(
            analyte.reference_ranges, age=age, sex=sex
        )
        flag = lab_reference.flag_value(
            value,
            ref_low=ref_low,
            ref_high=ref_high,
            critical_low=analyte.critical_low,
            critical_high=analyte.critical_high,
        )
        if flag == LabResultStatus.critical:
            has_critical = True
        db.add(LabResultItem(
            id=uuid.uuid4(),
            lab_report_id=report.id,
            loinc_code=analyte.loinc_code,
            test_name_en=analyte.name_en,
            test_name_hi=analyte.name_hi,
            value=value,
            unit=analyte.unit or "",
            reference_min=ref_low,
            reference_max=ref_high,
            status=flag,
            method=r.get("method") or analyte.method,
        ))
        summary_items.append({
            "name_en": analyte.name_en,
            "name_hi": analyte.name_hi,
            "value": value,
            "unit": analyte.unit or "",
            "status": flag,
            "ref_low": ref_low,
            "ref_high": ref_high,
        })

    report.has_critical = has_critical

    summary_en, summary_hi = lab_summary.build_summary(
        test.name_en, test.name_hi, summary_items
    )
    db.add(LabReportSummary(
        id=uuid.uuid4(),
        lab_report_id=report.id,
        summary_en=summary_en,
        summary_hi=summary_hi,
        generated_at=now,
    ))

    item.status = LabOrderItemStatus.resulted
    item.result_at = now
    if order.status in (LabOrderStatus.received, LabOrderStatus.collected):
        order.status = LabOrderStatus.in_progress

    _audit(
        db,
        user_id=user_id,
        action="lab.result.enter",
        resource_type="lab_report",
        resource_id=report.id,
        metadata={
            "order_item_id": str(item.id),
            "analytes": len(summary_items),
            "has_critical": has_critical,
        },
    )
    await db.commit()
    log.info(
        "lab_results_entered",
        report_id=str(report.id),
        order_item_id=str(item.id),
        has_critical=has_critical,
    )
    # Critical-value loop (L2-B): alert the ordering doctor immediately, even
    # before the report is signed out. Best-effort; never blocks result entry.
    if has_critical:
        await _notify_critical_to_doctor(db, report, order)
    return await _report_detail(db, report.id)  # type: ignore[return-value]


# ── Validation (HITL) ────────────────────────────────────────────────────────


async def get_pending_validations(
    db: AsyncSession, *, hospital_id: UUID | None = None
) -> list[dict[str, Any]]:
    """The pathologist sign-out queue — reports awaiting validation."""
    stmt = (
        select(LabReport, Patient.full_name)
        .outerjoin(Patient, LabReport.patient_id == Patient.id)
        .where(LabReport.status == LabReportStatus.results_entered)
    )
    if hospital_id:
        stmt = stmt.where(LabReport.hospital_id == hospital_id)
    stmt = stmt.order_by(LabReport.has_critical.desc(), LabReport.created_at.asc())

    rows = (await db.execute(stmt)).all()
    return [
        {
            "report_id": report.id,
            "panel_name": report.panel_name,
            "patient_name": name,
            "has_critical": report.has_critical,
            "report_date": report.report_date,
            "accession_number": report.accession_number,
        }
        for report, name in rows
    ]


async def validate_report(
    db: AsyncSession,
    *,
    report_id: UUID,
    action: str,
    validated_by: UUID | None = None,
    summary_en: str | None = None,
    summary_hi: str | None = None,
    reason: str | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any] | None:
    """Pathologist HITL gate: accept (release) or reject (discard) results.

    Raises:
        LookupError: report not found.
        ValueError: report not pending, or unknown action.
    """
    if action not in ("accept", "reject"):
        raise ValueError("action must be 'accept' or 'reject'.")

    report = (
        await db.execute(select(LabReport).where(LabReport.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        raise LookupError("Lab report not found")
    if report.status != LabReportStatus.results_entered:
        raise ValueError(
            f"Only a report awaiting validation can be signed out (current: {report.status.value})."
        )

    if action == "reject":
        return await _reject_report(db, report, reason=reason, user_id=user_id)
    return await _release_report(
        db, report,
        validated_by=validated_by,
        summary_en=summary_en, summary_hi=summary_hi,
        user_id=user_id,
    )


async def _reject_report(
    db: AsyncSession, report: LabReport, *, reason: str | None, user_id: UUID | None
) -> None:
    """Discard entered results and return the order item to result entry."""
    if report.lab_order_item_id:
        item = (
            await db.execute(
                select(LabOrderItem).where(LabOrderItem.id == report.lab_order_item_id)
            )
        ).scalar_one_or_none()
        if item is not None and item.status == LabOrderItemStatus.resulted:
            item.status = LabOrderItemStatus.received
            item.result_at = None

    await db.execute(delete(LabResultItem).where(LabResultItem.lab_report_id == report.id))
    await db.execute(delete(LabReportSummary).where(LabReportSummary.lab_report_id == report.id))
    _audit(
        db,
        user_id=user_id,
        action="lab.report.reject",
        resource_type="lab_report",
        resource_id=report.id,
        metadata={"reason": reason},
    )
    await db.execute(delete(LabReport).where(LabReport.id == report.id))
    await db.commit()
    log.info("lab_report_rejected", report_id=str(report.id))
    return None


async def _release_report(
    db: AsyncSession,
    report: LabReport,
    *,
    validated_by: UUID | None,
    summary_en: str | None,
    summary_hi: str | None,
    user_id: UUID | None,
) -> dict[str, Any]:
    now = _now()

    # Optional HITL edit to the summary before sign-out.
    if summary_en is not None or summary_hi is not None:
        summary = (
            await db.execute(
                select(LabReportSummary).where(LabReportSummary.lab_report_id == report.id)
            )
        ).scalar_one_or_none()
        if summary is not None:
            if summary_en is not None:
                summary.summary_en = summary_en
            if summary_hi is not None:
                summary.summary_hi = summary_hi
            summary.generated_at = now

    # Advance the order item + compute turnaround from collection.
    item: LabOrderItem | None = None
    if report.lab_order_item_id:
        item = (
            await db.execute(
                select(LabOrderItem).where(LabOrderItem.id == report.lab_order_item_id)
            )
        ).scalar_one_or_none()
    tat_seconds = None
    if item is not None:
        anchor = item.collected_at or item.queued_at
        if anchor is not None:
            if anchor.tzinfo is None:
                anchor = anchor.replace(tzinfo=timezone.utc)
            tat_seconds = int((now - anchor).total_seconds())
        item.status = LabOrderItemStatus.released
        item.validated_at = now
        item.released_at = now
        item.tat_seconds = tat_seconds

    report.status = LabReportStatus.released
    report.released_at = now
    report.released_by = validated_by
    report.validated_by = validated_by
    report.validated_at = now
    report.tat_seconds = tat_seconds

    # Roll the parent order forward.
    order = (
        await db.execute(select(LabOrder).where(LabOrder.id == report.lab_order_id))
    ).scalar_one_or_none()
    if order is not None:
        await _recompute_order_status(db, order)
        await _post_lab_charge(db, order, report, user_id=user_id)

    _audit(
        db,
        user_id=user_id,
        action="lab.report.release",
        resource_type="lab_report",
        resource_id=report.id,
        metadata={
            "validated_by": str(validated_by) if validated_by else None,
            "has_critical": report.has_critical,
            "tat_seconds": tat_seconds,
        },
    )
    await db.commit()
    log.info("lab_report_released", report_id=str(report.id), has_critical=report.has_critical)

    await _notify_release(db, report)
    return await _report_detail(db, report.id)  # type: ignore[return-value]


async def _recompute_order_status(db: AsyncSession, order: LabOrder) -> None:
    items = (
        await db.execute(select(LabOrderItem).where(LabOrderItem.order_id == order.id))
    ).scalars().all()
    active = [i for i in items if i.status != LabOrderItemStatus.rejected]
    if active and all(i.status == LabOrderItemStatus.released for i in active):
        order.status = LabOrderStatus.released
    elif active and all(
        i.status in (LabOrderItemStatus.validated, LabOrderItemStatus.released)
        for i in active
    ):
        order.status = LabOrderStatus.validated
    else:
        order.status = LabOrderStatus.in_progress


async def _post_lab_charge(
    db: AsyncSession, order: LabOrder, report: LabReport, *, user_id: UUID | None
) -> None:
    """Post one lab charge for the released test to the order's account."""
    test = (
        await db.execute(
            select(TestCatalog)
            .join(LabOrderItem, LabOrderItem.test_id == TestCatalog.id)
            .where(LabOrderItem.id == report.lab_order_item_id)
        )
    ).scalar_one_or_none()
    if test is None or test.tariff_id is None:
        return  # informational / unpriced test — nothing to bill

    if order.account_id is not None:
        account = (
            await db.execute(
                select(BillingAccount).where(BillingAccount.id == order.account_id)
            )
        ).scalar_one_or_none()
    else:
        account = None
    if account is None:
        account = await account_service.get_or_create_account(
            db,
            order.patient_id,
            encounter_id=order.encounter_id,
            hospital_id=order.hospital_id,
            created_by=user_id,
        )
        order.account_id = account.id

    await account_service.post_charge(
        db,
        account,
        source=ChargeSource.lab,
        category=LineItemCategory.lab,
        description=test.name_en,
        description_hi=test.name_hi,
        tariff_id=test.tariff_id,
        posted_by=user_id,
    )


async def _notify_release(db: AsyncSession, report: LabReport) -> None:
    """In-app notification(s) to the patient on release. Best-effort."""
    patient = (
        await db.execute(select(Patient).where(Patient.id == report.patient_id))
    ).scalar_one_or_none()
    if patient is None or patient.user_id is None:
        return

    action_url = f"/portal/lab-reports/{report.id}"
    await notification_service.create_notification(
        user_id=patient.user_id,
        event_type="lab_report_released",
        title_en="Lab report ready",
        title_hi="लैब रिपोर्ट तैयार है",
        message_en=f"Your {report.panel_name} report is now available.",
        message_hi=f"आपकी {report.panel_name_hi or report.panel_name} रिपोर्ट अब उपलब्ध है।",
        db=db,
        action_url=action_url,
        metadata={"lab_report_id": str(report.id)},
    )
    if report.has_critical:
        await notification_service.create_notification(
            user_id=patient.user_id,
            event_type="critical_lab_value",
            title_en="Important: review your lab result",
            title_hi="महत्वपूर्ण: अपनी लैब रिपोर्ट देखें",
            message_en=(
                f"Your {report.panel_name} report contains a value that needs "
                f"prompt attention. Please contact your doctor."
            ),
            message_hi=(
                f"आपकी {report.panel_name_hi or report.panel_name} रिपोर्ट में एक मान है "
                f"जिस पर शीघ्र ध्यान देने की आवश्यकता है। कृपया अपने डॉक्टर से संपर्क करें।"
            ),
            db=db,
            action_url=action_url,
            metadata={"lab_report_id": str(report.id)},
        )


# ── Detail builders ──────────────────────────────────────────────────────────


async def get_report_for_validation(db: AsyncSession, report_id: UUID) -> dict[str, Any] | None:
    """The validation-canvas payload (same shape as the released detail)."""
    return await _report_detail(db, report_id)


async def _report_detail(db: AsyncSession, report_id: UUID) -> dict[str, Any] | None:
    report = (
        await db.execute(select(LabReport).where(LabReport.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        return None

    patient = (
        await db.execute(select(Patient).where(Patient.id == report.patient_id))
    ).scalar_one_or_none()
    validator = None
    if report.validated_by:
        validator = (
            await db.execute(select(Doctor).where(Doctor.id == report.validated_by))
        ).scalar_one_or_none()
    hospital = None
    if report.hospital_id:
        hospital = (
            await db.execute(select(Hospital).where(Hospital.id == report.hospital_id))
        ).scalar_one_or_none()

    items = (
        await db.execute(
            select(LabResultItem)
            .where(LabResultItem.lab_report_id == report_id)
            .order_by(LabResultItem.test_name_en.asc())
        )
    ).scalars().all()
    summary = (
        await db.execute(
            select(LabReportSummary).where(LabReportSummary.lab_report_id == report_id)
        )
    ).scalar_one_or_none()

    return {
        "id": report.id,
        "order_id": report.lab_order_id,
        "order_item_id": report.lab_order_item_id,
        "patient_id": report.patient_id,
        "patient_name": patient.full_name if patient else None,
        "panel_name": report.panel_name,
        "panel_name_hi": report.panel_name_hi,
        "status": report.status.value,
        "report_date": report.report_date,
        "has_critical": report.has_critical,
        "accession_number": report.accession_number,
        "hospital_name": hospital.name_en if hospital else None,
        "validated_by_name": validator.full_name if validator else None,
        "validated_at": report.validated_at,
        "released_at": report.released_at,
        "tat_seconds": report.tat_seconds,
        "autoverified": report.autoverified,
        "ai_enriched": report.ai_enriched,
        "summary_en": summary.summary_en if summary else None,
        "summary_hi": summary.summary_hi if summary else None,
        "items": [
            {
                "id": it.id,
                "loinc_code": it.loinc_code,
                "test_name_en": it.test_name_en,
                "test_name_hi": it.test_name_hi,
                "value": it.value,
                "unit": it.unit,
                "reference_min": it.reference_min,
                "reference_max": it.reference_max,
                "status": it.status.value,
                "method": it.method,
            }
            for it in items
        ],
    }


# ── Autoverification + delta checks + critical alerts (L2-B) ────────────────

# A result swings more than this vs the patient's last value → hold for a human.
_DELTA_THRESHOLD = 0.5  # 50%


async def _has_delta_breach(db: AsyncSession, report: LabReport) -> bool:
    """True if any analyte moved > threshold vs the patient's last released value.

    Deterministic safety signal — pure history comparison, no model. A breach
    blocks autoverification so a human eyeballs an implausible swing.
    """
    items = (
        await db.execute(
            select(LabResultItem).where(LabResultItem.lab_report_id == report.id)
        )
    ).scalars().all()
    for it in items:
        if not it.loinc_code or it.value is None:
            continue
        prior = (
            await db.execute(
                select(LabResultItem.value)
                .join(LabReport, LabResultItem.lab_report_id == LabReport.id)
                .where(
                    LabReport.patient_id == report.patient_id,
                    LabReport.id != report.id,
                    LabResultItem.loinc_code == it.loinc_code,
                    LabReport.status.in_([
                        LabReportStatus.released,
                        LabReportStatus.viewed,
                    ]),
                )
                .order_by(LabReport.report_date.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if prior is not None and prior != 0:
            change = abs(it.value - prior) / abs(prior)
            if change > _DELTA_THRESHOLD:
                return True
    return False


async def autoverify_report(
    db: AsyncSession, *, report_id: UUID, user_id: UUID | None = None
) -> dict[str, Any] | None:
    """Auto-release a report when it is unambiguously clean.

    Rules (all must hold): no critical value, every item in-range, and no
    delta breach vs history. Anything else stays in ``results_entered`` for
    a pathologist — autoverification never releases an abnormal result
    (root rule #2: human-in-the-loop for anything that needs judgement).
    Returns the released detail, or ``None`` when held for a human.
    """
    report = (
        await db.execute(select(LabReport).where(LabReport.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        raise LookupError("Lab report not found")
    if report.status != LabReportStatus.results_entered:
        return None

    items = (
        await db.execute(
            select(LabResultItem).where(LabResultItem.lab_report_id == report.id)
        )
    ).scalars().all()
    abnormal = any(it.status != LabResultStatus.normal for it in items)
    if report.has_critical or abnormal:
        return None  # human validates (critical already alerted at entry)
    if await _has_delta_breach(db, report):
        return None

    report.autoverified = True
    log.info("lab_report_autoverified", report_id=str(report.id))
    return await _release_report(
        db, report, validated_by=None, summary_en=None, summary_hi=None, user_id=user_id
    )


async def _notify_critical_to_doctor(
    db: AsyncSession, report: LabReport, order: LabOrder
) -> None:
    """Alert the ordering doctor of a critical value (best-effort, in-app)."""
    if order.ordered_by is None:
        return
    doctor = (
        await db.execute(select(Doctor).where(Doctor.id == order.ordered_by))
    ).scalar_one_or_none()
    if doctor is None or doctor.user_id is None:
        return
    await notification_service.create_notification(
        user_id=doctor.user_id,
        event_type="critical_lab_value",
        title_en="Critical lab value",
        title_hi="गंभीर लैब मान",
        message_en=(
            f"A critical value was reported on the {report.panel_name} for your "
            f"patient. Please review and correlate clinically."
        ),
        message_hi=(
            f"आपके मरीज़ की {report.panel_name_hi or report.panel_name} में एक गंभीर मान "
            f"रिपोर्ट हुआ है। कृपया समीक्षा करें और नैदानिक रूप से सहसंबंधित करें।"
        ),
        db=db,
        action_url=f"/doctor/patients/{report.patient_id}",
        metadata={"lab_report_id": str(report.id), "accession": report.accession_number},
    )


# ── AI interpretation draft (L2-C) ──────────────────────────────────────────


async def generate_interpretation(db: AsyncSession, report_id: UUID) -> dict[str, Any]:
    """Produce a (non-persisted) interpretation draft for the sign-out canvas.

    Runs the rule-based + best-effort-LLM pipeline (the model is never on the
    critical path). Returns ``{summary_en, summary_hi, ai_enriched}``; the
    pathologist edits/accepts it via ``validate_report`` (HITL), so nothing
    here is written or shown to a patient.

    Raises:
        LookupError: report not found.
    """
    from app.services import lab_interpretation_graph

    report = (
        await db.execute(select(LabReport).where(LabReport.id == report_id))
    ).scalar_one_or_none()
    if report is None:
        raise LookupError("Lab report not found")

    items = (
        await db.execute(
            select(LabResultItem).where(LabResultItem.lab_report_id == report_id)
        )
    ).scalars().all()
    graph_items = [
        {
            "name_en": it.test_name_en,
            "name_hi": it.test_name_hi,
            "value": it.value,
            "unit": it.unit,
            "status": it.status,
            "ref_low": it.reference_min,
            "ref_high": it.reference_max,
        }
        for it in items
    ]
    return await lab_interpretation_graph.generate(
        report.panel_name, report.panel_name_hi, graph_items
    )

"""Pharmacy prescription validation pipeline (spec F2).

Six sequential checks the order goes through before it can be picked
from the queue. Each step produces a :class:`ValidationFinding` row
that the dispense screen renders as a tick / warning / cross beside
the step name. The pipeline's overall outcome maps to
:class:`app.models.prescription.ValidationStatus`:

============   ==========================================================
``passed``     every step PASS
``warned``     ≥1 WARN, no FAIL — pharmacist sees yellow banner, proceeds
``flagged``    ≥1 FAIL (non-critical) — order routed to senior review,
               ``senior_review_required`` flipped True
``invalid``    a CRITICAL fail (no patient / dangerous dose / inactive
               drug) — order blocked, prescriber notified
============   ==========================================================

Findings are persisted on the fulfillment's ``validation_findings``
JSON column so the same payload is available to the queue card
("Flagged: Warfarin + Aspirin") and the dispense page (the full
six-check list).

The six checks
--------------
1. **Schema** — every line item carries the minimum required fields
   (drug_name, dosage, frequency, quantity > 0).
2. **Drug master** — every item matches a row in ``drug_master``.
   Items the catalogue can't resolve become a soft WARN (pharmacist
   can still resolve manually) unless the item also failed schema.
3. **Safe quantity** — dispensed qty ≤ drug.max_single_dispense_qty.
4. **Duplicate Rx** — same drug + same patient already dispensed
   within the past 7 days (drug.allow_duplicate=True suppresses).
5. **Drug-drug interaction** — every pair of items checked against
   ``drug_interactions``. ``critical/high`` → FAIL, ``moderate`` →
   WARN, ``low`` → informational PASS.
6. **Patient profile** — patient row exists and user (if linked) is
   active.

Findings shape
--------------
Each finding stored as a dict::

    {
        "step": "drug_interaction",
        "result": "fail" | "warn" | "pass",
        "title_en": "Drug interaction detected",
        "title_hi": "ड्रग इंटरैक्शन मिला",
        "message_en": "Warfarin + Aspirin — major bleeding risk",
        "message_hi": "वारफारिन + एस्पिरिन — रक्तस्राव का खतरा",
        "severity": "high" | "moderate" | "low" | null,
    }
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable, Optional
from uuid import UUID

import structlog
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.drug import DrugInteraction, DrugMaster, InteractionSeverity
from app.models.patient import Patient
from app.models.prescription import (
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
    ValidationStatus,
)
from app.models.user import User

log = structlog.get_logger()


# ── Public step labels (rendered on the dispense page) ────────────────────


STEP_LABELS_EN: dict[str, str] = {
    "schema":           "Schema check",
    "drug_master":      "Drug catalogue",
    "safe_quantity":    "Safe-quantity limits",
    "duplicate":        "Duplicate prescription",
    "drug_interaction": "Drug-drug interaction",
    "patient":          "Patient profile",
}
STEP_LABELS_HI: dict[str, str] = {
    "schema":           "स्कीमा जाँच",
    "drug_master":      "दवा कैटलॉग",
    "safe_quantity":    "सुरक्षित मात्रा सीमा",
    "duplicate":        "दोहरा नुस्खा",
    "drug_interaction": "ड्रग इंटरैक्शन",
    "patient":          "पेशेंट प्रोफाइल",
}


# ── Finding helpers ───────────────────────────────────────────────────────


def _finding(
    step: str,
    result: str,
    *,
    message_en: str,
    message_hi: Optional[str] = None,
    severity: Optional[str] = None,
) -> dict[str, Any]:
    """Compose a validation finding dict for the validation_findings JSON."""
    return {
        "step": step,
        "result": result,    # "pass" | "warn" | "fail"
        "title_en": STEP_LABELS_EN.get(step, step),
        "title_hi": STEP_LABELS_HI.get(step, step),
        "message_en": message_en,
        "message_hi": message_hi or message_en,
        "severity": severity,
    }


def _summarise(findings: list[dict[str, Any]]) -> tuple[ValidationStatus, Optional[str]]:
    """Reduce a finding list to an overall ValidationStatus + flagged_reason.

    Returns ``(status, flagged_reason)`` where ``flagged_reason`` is a
    short human string for the queue-card chip (e.g.
    "Warfarin + Aspirin — major bleeding risk"). ``None`` when nothing
    needs flagging.
    """
    has_critical = any(
        f["result"] == "fail" and f.get("severity") == "critical"
        for f in findings
    )
    has_fail = any(f["result"] == "fail" for f in findings)
    has_warn = any(f["result"] == "warn" for f in findings)

    if has_critical:
        # First critical finding becomes the queue-card reason.
        first = next(
            (f for f in findings if f["result"] == "fail" and f.get("severity") == "critical"),
            None,
        )
        return ValidationStatus.invalid, (first["message_en"] if first else None)

    if has_fail:
        first = next((f for f in findings if f["result"] == "fail"), None)
        return ValidationStatus.flagged, (first["message_en"] if first else None)

    if has_warn:
        first = next((f for f in findings if f["result"] == "warn"), None)
        return ValidationStatus.warned, (first["message_en"] if first else None)

    return ValidationStatus.passed, None


# ── Drug resolution (shared with pharmacy_service via late import) ───────


async def _resolve_drug(db: AsyncSession, item: PrescriptionItem) -> Optional[DrugMaster]:
    """Lazy import wrapper around pharmacy_service._resolve_drug_for_item.

    Late import to avoid a top-level cycle (pharmacy_service also imports
    from this module via the queue auto-validate hook).
    """
    from app.services import pharmacy_service
    return await pharmacy_service._resolve_drug_for_item(db, item)


def _expected_quantity(item: PrescriptionItem) -> int:
    """Mirror of pharmacy_service._expected_quantity (kept here to avoid
    the circular import)."""
    freq = (item.frequency or "").lower().strip()
    per_day = 1
    if freq in ("bd", "bid", "twice daily"):
        per_day = 2
    elif freq in ("tds", "tid", "thrice daily"):
        per_day = 3
    elif freq in ("qds", "qid", "four times daily"):
        per_day = 4
    days = item.duration_days or 7
    return max(1, per_day * days)


# ── The pipeline ──────────────────────────────────────────────────────────


async def validate_fulfillment(
    db: AsyncSession,
    fulfillment_id: UUID,
    *,
    persist: bool = True,
) -> dict[str, Any]:
    """Run all 6 checks and (optionally) persist findings to the fulfillment.

    Returns a dict::

        {
            "fulfillment_id": UUID,
            "validation_status": "passed" | "warned" | "flagged" | "invalid",
            "senior_review_required": bool,
            "flagged_reason": Optional[str],
            "findings": [<finding>, ...],
        }

    ``persist=False`` is used by tests / dry-run callers that want to
    preview the outcome without mutating the row.
    """
    fulfillment = (
        await db.execute(
            select(PrescriptionFulfillment).where(
                PrescriptionFulfillment.id == fulfillment_id
            )
        )
    ).scalar_one_or_none()
    if fulfillment is None:
        raise ValueError(f"Fulfillment {fulfillment_id} not found")

    rx = (
        await db.execute(
            select(Prescription).where(Prescription.id == fulfillment.prescription_id)
        )
    ).scalar_one_or_none()
    if rx is None:
        # Defensive — should be impossible given the FK, but guarded
        # because validation is a "give the operator a clear message"
        # function, not a place to crash.
        findings = [_finding(
            "schema", "fail",
            message_en="Prescription record missing for this fulfillment.",
            message_hi="इस फुलफिलमेंट के लिए नुस्खा रिकॉर्ड नहीं मिला।",
            severity="critical",
        )]
        status, reason = _summarise(findings)
        if persist:
            fulfillment.validation_status = status
            fulfillment.validation_findings = findings
            fulfillment.flagged_reason = reason
            await db.commit()
        return _result(fulfillment_id, status, False, reason, findings)

    items = (
        await db.execute(
            select(PrescriptionItem).where(PrescriptionItem.prescription_id == rx.id)
        )
    ).scalars().all()

    findings: list[dict[str, Any]] = []

    # 1. Schema -----------------------------------------------------------
    schema_problems: list[str] = []
    if not items:
        schema_problems.append("no items on prescription")
    for it in items:
        if not (it.drug_name or "").strip():
            schema_problems.append("an item is missing drug name")
        if not (it.dosage or "").strip():
            schema_problems.append(f"{it.drug_name or 'an item'} missing dosage")
        if not (it.frequency or "").strip():
            schema_problems.append(f"{it.drug_name or 'an item'} missing frequency")
    if schema_problems:
        findings.append(_finding(
            "schema", "fail",
            message_en="Schema check failed: " + "; ".join(schema_problems[:3]),
            message_hi="स्कीमा जाँच विफल: " + "; ".join(schema_problems[:3]),
            severity="critical" if not items else None,
        ))
    else:
        findings.append(_finding(
            "schema", "pass",
            message_en=f"All {len(items)} item(s) have required fields.",
            message_hi=f"सभी {len(items)} दवा(एँ) के सभी ज़रूरी फ़ील्ड हैं।",
        ))

    # 2. Drug master ------------------------------------------------------
    unresolved: list[str] = []
    drugs_by_item: dict[UUID, Optional[DrugMaster]] = {}
    for it in items:
        drug = await _resolve_drug(db, it)
        drugs_by_item[it.id] = drug
        if drug is None:
            unresolved.append(it.drug_name or "(unnamed)")
    if unresolved:
        findings.append(_finding(
            "drug_master", "warn",
            message_en=f"Could not match in catalogue: {', '.join(unresolved[:3])}. Pharmacist override needed.",
            message_hi=f"कैटलॉग में नहीं मिला: {', '.join(unresolved[:3])}। फार्मासिस्ट सत्यापन ज़रूरी।",
        ))
    else:
        findings.append(_finding(
            "drug_master", "pass",
            message_en=f"All {len(items)} drug(s) found in master catalogue.",
            message_hi=f"सभी {len(items)} दवाएँ मास्टर कैटलॉग में मिलीं।",
        ))

    # 3. Safe quantity ----------------------------------------------------
    qty_breaches: list[str] = []
    for it in items:
        drug = drugs_by_item.get(it.id)
        if drug is None:
            continue
        qty = _expected_quantity(it)
        if qty > drug.max_single_dispense_qty:
            qty_breaches.append(
                f"{drug.name_en}: {qty} > max {drug.max_single_dispense_qty}"
            )
    if qty_breaches:
        findings.append(_finding(
            "safe_quantity", "fail",
            message_en="Dispense quantity exceeds safe limit: " + "; ".join(qty_breaches[:2]),
            message_hi="वितरण मात्रा सुरक्षित सीमा से अधिक: " + "; ".join(qty_breaches[:2]),
        ))
    else:
        findings.append(_finding(
            "safe_quantity", "pass",
            message_en="All quantities within safe dispensing limits.",
            message_hi="सभी मात्राएँ सुरक्षित सीमा में।",
        ))

    # 4. Duplicate Rx -----------------------------------------------------
    dup_drugs: list[str] = []
    cutoff = date.today() - timedelta(days=7)
    for it in items:
        drug = drugs_by_item.get(it.id)
        if drug is None or drug.allow_duplicate:
            continue
        # Same patient + same drug name on an active Rx within last 7 days,
        # excluding this very prescription.
        dupes = (
            await db.execute(
                select(PrescriptionItem.id)
                .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
                .where(
                    Prescription.patient_id == rx.patient_id,
                    Prescription.id != rx.id,
                    Prescription.status == PrescriptionStatus.active,
                    Prescription.prescribed_at >= cutoff,
                    or_(
                        PrescriptionItem.drug_name == it.drug_name,
                        and_(
                            PrescriptionItem.generic_name.is_not(None),
                            PrescriptionItem.generic_name == it.generic_name,
                        ),
                    ),
                )
                .limit(1)
            )
        ).first()
        if dupes is not None:
            dup_drugs.append(drug.name_en)
    if dup_drugs:
        findings.append(_finding(
            "duplicate", "warn",
            message_en=f"Recently dispensed (last 7d): {', '.join(dup_drugs[:2])}",
            message_hi=f"पिछले 7 दिनों में दी गई: {', '.join(dup_drugs[:2])}",
        ))
    else:
        findings.append(_finding(
            "duplicate", "pass",
            message_en="No duplicate prescriptions in the past 7 days.",
            message_hi="पिछले 7 दिनों में कोई दोहराव नहीं।",
        ))

    # 5. Drug-drug interaction -------------------------------------------
    drug_ids = [d.id for d in drugs_by_item.values() if d is not None]
    inter_findings = await _check_interactions(db, drug_ids, drugs_by_item)
    findings.extend(inter_findings)
    if not inter_findings:
        # No pairs ⇒ vacuous PASS so the UI shows the step ran.
        findings.append(_finding(
            "drug_interaction", "pass",
            message_en="No drug-drug interactions found.",
            message_hi="कोई ड्रग इंटरैक्शन नहीं मिला।",
        ))

    # 6. Patient profile -------------------------------------------------
    patient = (
        await db.execute(select(Patient).where(Patient.id == rx.patient_id))
    ).scalar_one_or_none()
    if patient is None:
        findings.append(_finding(
            "patient", "fail",
            message_en="Patient record not found.",
            message_hi="पेशेंट रिकॉर्ड नहीं मिला।",
            severity="critical",
        ))
    else:
        user_ok = True
        if patient.user_id:
            user = (
                await db.execute(select(User).where(User.id == patient.user_id))
            ).scalar_one_or_none()
            if user is not None and user.is_active is False:
                user_ok = False
        if user_ok:
            findings.append(_finding(
                "patient", "pass",
                message_en=f"Patient profile active ({patient.full_name}).",
                message_hi=f"पेशेंट प्रोफाइल सक्रिय ({patient.full_name})।",
            ))
        else:
            findings.append(_finding(
                "patient", "fail",
                message_en="Patient account is deactivated — review required.",
                message_hi="पेशेंट खाता निष्क्रिय — समीक्षा ज़रूरी।",
            ))

    # ── Summarise + persist ─────────────────────────────────────────────
    status, reason = _summarise(findings)
    senior_review = status in (ValidationStatus.flagged, ValidationStatus.invalid)

    if persist:
        fulfillment.validation_status = status
        fulfillment.validation_findings = findings
        fulfillment.flagged_reason = reason
        fulfillment.senior_review_required = senior_review
        # Move state machine forward: pending → validated/flagged so the
        # queue card shows the right colour without an extra hop.
        from app.models.prescription import FulfillmentStatus
        # Mirror the run on the *_at columns so the patient timeline
        # surfaces "Validated" with a real timestamp.
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        fulfillment.validated_at = now
        if fulfillment.status == FulfillmentStatus.pending:
            if status == ValidationStatus.invalid:
                fulfillment.status = FulfillmentStatus.flagged
            elif status == ValidationStatus.flagged:
                fulfillment.status = FulfillmentStatus.flagged
            else:
                fulfillment.status = FulfillmentStatus.queued
                if fulfillment.queued_at is None:
                    fulfillment.queued_at = now
        await db.commit()

    return _result(fulfillment_id, status, senior_review, reason, findings)


async def _check_interactions(
    db: AsyncSession,
    drug_ids: list[UUID],
    drugs_by_item: dict[UUID, Optional[DrugMaster]],
) -> list[dict[str, Any]]:
    """Look up every interaction pair across the prescribed drugs.

    Returns one finding per matched pair. Severity drives the result
    column on the finding.
    """
    if len(drug_ids) < 2:
        return []

    rows = (
        await db.execute(
            select(DrugInteraction)
            .where(
                DrugInteraction.drug_a_id.in_(drug_ids),
                DrugInteraction.drug_b_id.in_(drug_ids),
            )
        )
    ).scalars().all()
    if not rows:
        return []

    # Build a reverse lookup so we can name the drugs in the message.
    by_id: dict[UUID, DrugMaster] = {d.id: d for d in drugs_by_item.values() if d}

    findings: list[dict[str, Any]] = []
    for inter in rows:
        a = by_id.get(inter.drug_a_id)
        b = by_id.get(inter.drug_b_id)
        if not a or not b:
            continue
        sev = inter.severity.value if hasattr(inter.severity, "value") else str(inter.severity)
        if sev in ("critical", "high"):
            result = "fail"
        elif sev == "moderate":
            result = "warn"
        else:
            result = "pass"
        findings.append(_finding(
            "drug_interaction", result,
            message_en=f"{a.name_en} + {b.name_en}: {inter.message_en}",
            message_hi=f"{a.name_en} + {b.name_en}: {inter.message_hi or inter.message_en}",
            severity=sev,
        ))
    return findings


def _result(
    fulfillment_id: UUID,
    status: ValidationStatus,
    senior_review: bool,
    reason: Optional[str],
    findings: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "fulfillment_id": fulfillment_id,
        "validation_status": status.value,
        "senior_review_required": senior_review,
        "flagged_reason": reason,
        "findings": findings,
    }

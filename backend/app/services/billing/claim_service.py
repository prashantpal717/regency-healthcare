"""Insurance / TPA claim service — the cashless claim lifecycle (Epic E6).

Drives a claim through eligibility → preauth → submitted → queried →
approved → settled / denied, recording an append-only event history. On
settlement a payment (method ``insurance``) is posted to the account so the
balance reflects the payout; the residual is the patient's co-pay.

Vendor-agnostic; money is integer paise. The single ``apply_transition``
entry point keeps the state machine in one place.
"""

from __future__ import annotations

import enum
import uuid
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing_account import BillingAccount
from app.models.billing_catalog import Payer
from app.models.insurance_claim import ClaimEvent, ClaimStatus, InsuranceClaim
from app.models.invoice import Invoice, PaymentMethod
from app.models.patient import Patient
from app.services.billing import account_service

log = structlog.get_logger()

_TERMINAL = {ClaimStatus.settled, ClaimStatus.denied}


class ClaimError(ValueError):
    """Raised for invalid claim transitions / inputs."""


class ClaimAction(str, enum.Enum):
    preauth = "preauth"
    submit = "submit"
    query = "query"
    approve = "approve"
    settle = "settle"
    deny = "deny"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _claim_number() -> str:
    return f"CLM-{_utcnow():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def _receipt_number() -> str:
    return f"RCP-{_utcnow():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


async def _add_event(
    db: AsyncSession, claim: InsuranceClaim, *, note: str | None, actor_id: UUID | None
) -> None:
    db.add(ClaimEvent(claim_id=claim.id, status=claim.status, note=note, actor_id=actor_id))


def _serialize(claim: InsuranceClaim) -> dict[str, Any]:
    return {
        "id": claim.id,
        "claim_number": claim.claim_number,
        "account_id": claim.account_id,
        "payer_id": claim.payer_id,
        "patient_id": claim.patient_id,
        "policy_no": claim.policy_no,
        "member_id": claim.member_id,
        "preauth_no": claim.preauth_no,
        "payer_claim_no": claim.payer_claim_no,
        "status": claim.status.value,
        "claimed_paise": claim.claimed_paise,
        "approved_paise": claim.approved_paise,
        "settled_paise": claim.settled_paise,
        "disallowed_paise": claim.disallowed_paise,
        "copay_paise": claim.copay_paise,
        "sum_insured_paise": claim.sum_insured_paise,
        "preauth_valid_until": claim.preauth_valid_until,
        "document_ref": claim.document_ref,
        "notes": claim.notes,
        "submitted_at": claim.submitted_at,
        "approved_at": claim.approved_at,
        "settled_at": claim.settled_at,
        "created_at": claim.created_at,
    }


# ── Create / read ────────────────────────────────────────────────────


async def create_claim(
    db: AsyncSession,
    *,
    account_id: UUID,
    payer_id: UUID,
    policy_no: str | None,
    member_id: str | None,
    claimed_paise: int,
    copay_paise: int = 0,
    created_by: UUID | None = None,
) -> dict[str, Any]:
    account = (
        await db.execute(select(BillingAccount).where(BillingAccount.id == account_id))
    ).scalar_one_or_none()
    if account is None:
        raise LookupError("Billing account not found")
    payer = (
        await db.execute(select(Payer).where(Payer.id == payer_id))
    ).scalar_one_or_none()
    if payer is None:
        raise LookupError("Payer not found")

    claim = InsuranceClaim(
        account_id=account_id,
        payer_id=payer_id,
        patient_id=account.patient_id,
        claim_number=_claim_number(),
        policy_no=policy_no,
        member_id=member_id,
        status=ClaimStatus.eligibility,
        claimed_paise=int(claimed_paise),
        copay_paise=int(copay_paise),
        nhcx_payload={
            "policyNo": policy_no, "memberId": member_id,
            "claimedPaise": int(claimed_paise), "payer": payer.name,
            "status": ClaimStatus.eligibility.value,
        },
        created_by=created_by,
    )
    db.add(claim)
    await db.flush()
    await _add_event(db, claim, note="Claim created (eligibility check)", actor_id=created_by)
    await db.commit()
    await db.refresh(claim)
    log.info("billing_claim_created", claim_id=str(claim.id))
    return await get_claim(db, claim.id)


async def get_claim(db: AsyncSession, claim_id: UUID) -> dict[str, Any]:
    claim = (
        await db.execute(select(InsuranceClaim).where(InsuranceClaim.id == claim_id))
    ).scalar_one_or_none()
    if claim is None:
        raise LookupError("Claim not found")

    payer_name = (
        await db.execute(select(Payer.name).where(Payer.id == claim.payer_id))
    ).scalar_one_or_none()
    patient_name = (
        await db.execute(select(Patient.full_name).where(Patient.id == claim.patient_id))
    ).scalar_one_or_none()
    events = (
        await db.execute(
            select(ClaimEvent).where(ClaimEvent.claim_id == claim_id)
            .order_by(ClaimEvent.created_at.asc())
        )
    ).scalars().all()

    data = _serialize(claim)
    data["payer_name"] = payer_name
    data["patient_name"] = patient_name
    data["events"] = [
        {"id": e.id, "status": e.status.value, "note": e.note, "at": e.created_at}
        for e in events
    ]
    return data


async def list_claims(
    db: AsyncSession,
    *,
    status: str | None = None,
    account_id: UUID | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    stmt = (
        select(InsuranceClaim, Payer.name, Patient.full_name)
        .join(Payer, InsuranceClaim.payer_id == Payer.id)
        .join(Patient, InsuranceClaim.patient_id == Patient.id)
    )
    if status:
        stmt = stmt.where(InsuranceClaim.status == status)
    if account_id is not None:
        stmt = stmt.where(InsuranceClaim.account_id == account_id)
    stmt = stmt.order_by(InsuranceClaim.created_at.desc()).offset((page - 1) * size).limit(size)
    rows = (await db.execute(stmt)).all()
    out = []
    for claim, payer_name, patient_name in rows:
        d = _serialize(claim)
        d["payer_name"] = payer_name
        d["patient_name"] = patient_name
        out.append(d)
    return out


# ── State machine ────────────────────────────────────────────────────


async def apply_transition(
    db: AsyncSession,
    claim_id: UUID,
    action: str,
    *,
    data: dict[str, Any],
    actor_id: UUID | None = None,
) -> dict[str, Any]:
    """Advance a claim. Raises ``ClaimError`` on an invalid transition."""
    try:
        act = ClaimAction(action)
    except ValueError as exc:
        raise ClaimError(f"Unknown claim action: {action!r}") from exc

    claim = (
        await db.execute(select(InsuranceClaim).where(InsuranceClaim.id == claim_id))
    ).scalar_one_or_none()
    if claim is None:
        raise LookupError("Claim not found")
    if claim.status in _TERMINAL:
        raise ClaimError("This claim is already closed.")

    note = data.get("note")

    if act is ClaimAction.preauth:
        claim.preauth_no = data.get("preauth_no")
        if data.get("approved_paise") is not None:
            claim.approved_paise = int(data["approved_paise"])
        if data.get("sum_insured_paise") is not None:
            claim.sum_insured_paise = int(data["sum_insured_paise"])
        if data.get("preauth_valid_until") is not None:
            claim.preauth_valid_until = data["preauth_valid_until"]
        if data.get("document_ref") is not None:
            claim.document_ref = data["document_ref"]
        claim.status = ClaimStatus.preauth
    elif act is ClaimAction.submit:
        claim.payer_claim_no = data.get("payer_claim_no")
        claim.status = ClaimStatus.submitted
        claim.submitted_at = _utcnow()
    elif act is ClaimAction.query:
        claim.status = ClaimStatus.queried
    elif act is ClaimAction.approve:
        if data.get("approved_paise") is None:
            raise ClaimError("approved_paise is required to approve a claim.")
        claim.approved_paise = int(data["approved_paise"])
        claim.disallowed_paise = int(data.get("disallowed_paise") or 0)
        if data.get("copay_paise") is not None:
            claim.copay_paise = int(data["copay_paise"])
        claim.status = ClaimStatus.approved
        claim.approved_at = _utcnow()
    elif act is ClaimAction.settle:
        if claim.status is not ClaimStatus.approved:
            raise ClaimError("Approve the claim before settling it.")
        settled = int(data.get("settled_paise") if data.get("settled_paise") is not None
                      else claim.approved_paise)
        if settled <= 0:
            raise ClaimError("Settlement amount must be positive.")
        claim.settled_paise = settled
        claim.status = ClaimStatus.settled
        claim.settled_at = _utcnow()
        await _post_settlement_payment(db, claim, settled, actor_id)
    elif act is ClaimAction.deny:
        claim.status = ClaimStatus.denied

    if isinstance(claim.nhcx_payload, dict):
        claim.nhcx_payload = {**claim.nhcx_payload, "status": claim.status.value}
    if note:
        claim.notes = note
    await _add_event(db, claim, note=note, actor_id=actor_id)
    await db.commit()
    log.info(
        "billing_claim_transition",
        claim_id=str(claim_id), action=action, status=claim.status.value,
    )
    return await get_claim(db, claim_id)


async def _post_settlement_payment(
    db: AsyncSession, claim: InsuranceClaim, amount_paise: int, actor_id: UUID | None
) -> None:
    account = (
        await db.execute(select(BillingAccount).where(BillingAccount.id == claim.account_id))
    ).scalar_one()
    invoice = (
        await db.execute(
            select(Invoice).where(Invoice.account_id == claim.account_id)
            .order_by(Invoice.invoice_date.desc()).limit(1)
        )
    ).scalar_one_or_none()
    await account_service.record_payment(
        db, invoice=invoice, account=account, amount_paise=amount_paise,
        method=PaymentMethod.insurance,
        reference_no=f"CLAIM {claim.claim_number}", receipt_no=_receipt_number(),
        recorded_by=actor_id,
    )

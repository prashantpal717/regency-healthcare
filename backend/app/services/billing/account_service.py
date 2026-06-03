"""Billing account service — the consolidated charge & invoice writer (E3).

This is the single place charges are posted and invoices are generated, so
front-desk, pharmacy, and (later) OPD/IPD/lab all flow through one ledger
instead of each writing invoices directly. The pattern:

    account = get_or_create_account(...)        # accrual container
    charge  = post_charge(account, ...)         # priced line (tariff or ad-hoc)
    invoice = generate_invoice(account, ...)     # GST document from charges
    record_payment(invoice, account, ...)        # receipt / advance

Money is integer paise (E1). Pricing of tariff-linked charges goes through
the E2 resolver. Vendor-agnostic (no FastAPI imports); callers own the
transaction boundary (these helpers ``flush`` but do not ``commit``).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing_account import (
    BillingAccount,
    BillingAccountStatus,
    BillingAccountType,
    Charge,
    ChargeSource,
)
from app.models.billing_catalog import Payer, Tariff
from app.models.invoice import (
    Invoice,
    InvoiceLineItem,
    InvoiceStatus,
    LineItemCategory,
    Payment,
    PaymentMethod,
)
from app.services.billing import tariff_service
from app.services.billing.money import apply_pct

log = structlog.get_logger()


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _account_number() -> str:
    return f"ACC-{_utcnow():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


# ── Account lifecycle ────────────────────────────────────────────────


async def get_or_create_account(
    db: AsyncSession,
    patient_id: UUID,
    *,
    appointment_id: UUID | None = None,
    encounter_id: UUID | None = None,
    hospital_id: UUID | None = None,
    payer_id: UUID | None = None,
    account_type: BillingAccountType = BillingAccountType.opd,
    admitted_at: datetime | None = None,
    created_by: UUID | None = None,
) -> BillingAccount:
    """Return the open account for a visit, creating one if needed.

    Identity is the appointment or encounter: when one is supplied an existing
    **open** account for it is reused (so all of a visit's charges land in one
    place). With neither (e.g. an ad-hoc pharmacy sale) a fresh account is
    always created. The rate plan is resolved from the payer.
    """
    if appointment_id is not None or encounter_id is not None:
        stmt = select(BillingAccount).where(
            BillingAccount.status == BillingAccountStatus.open,
        )
        if appointment_id is not None:
            stmt = stmt.where(BillingAccount.appointment_id == appointment_id)
        else:
            stmt = stmt.where(BillingAccount.encounter_id == encounter_id)
        existing = (await db.execute(stmt.limit(1))).scalar_one_or_none()
        if existing is not None:
            return existing

    rate_plan_id = None
    if payer_id is not None:
        payer = (
            await db.execute(select(Payer).where(Payer.id == payer_id))
        ).scalar_one_or_none()
        rate_plan_id = payer.rate_plan_id if payer else None

    account = BillingAccount(
        account_number=_account_number(),
        patient_id=patient_id,
        appointment_id=appointment_id,
        encounter_id=encounter_id,
        hospital_id=hospital_id,
        payer_id=payer_id,
        rate_plan_id=rate_plan_id,
        status=BillingAccountStatus.open,
        account_type=account_type,
        admitted_at=admitted_at,
        created_by=created_by,
    )
    db.add(account)
    await db.flush()
    log.info("billing_account_created", account_id=str(account.id))
    return account


# ── Charge posting ───────────────────────────────────────────────────


async def post_charge(
    db: AsyncSession,
    account: BillingAccount,
    *,
    source: ChargeSource,
    category: LineItemCategory,
    description: str,
    description_hi: str | None = None,
    quantity: int = 1,
    tariff_id: UUID | None = None,
    unit_price_paise: int | None = None,
    gst_rate: float | None = None,
    is_taxable: bool | None = None,
    discount_paise: int = 0,
    posted_by: UUID | None = None,
) -> Charge:
    """Post one priced charge line to an account.

    Tariff-linked charges (``tariff_id`` set, no explicit ``unit_price_paise``)
    are priced via the E2 resolver against the account's rate plan; ad-hoc
    charges supply ``unit_price_paise`` (+ optional ``gst_rate``/``is_taxable``)
    directly. GST is computed on the post-discount base.
    """
    if tariff_id is not None and unit_price_paise is None:
        tariff = (
            await db.execute(select(Tariff).where(Tariff.id == tariff_id))
        ).scalar_one_or_none()
        if tariff is None:
            raise LookupError("Tariff not found")
        unit_price_paise = await tariff_service.resolve_price_paise(
            db, tariff, account.rate_plan_id
        )
        if gst_rate is None:
            gst_rate = tariff.gst_rate
        if is_taxable is None:
            is_taxable = tariff.is_taxable

    if unit_price_paise is None:
        raise ValueError("A unit price is required for an ad-hoc charge.")

    gst_rate = gst_rate or 0.0
    is_taxable = bool(is_taxable)

    gross = int(unit_price_paise) * int(quantity)
    taxable_base = gross - int(discount_paise)
    gst_paise = apply_pct(taxable_base, gst_rate) if is_taxable else 0
    total = taxable_base + gst_paise

    charge = Charge(
        account_id=account.id,
        tariff_id=tariff_id,
        source=source,
        description=description,
        description_hi=description_hi,
        category=category,
        quantity=quantity,
        unit_price_paise=int(unit_price_paise),
        discount_paise=int(discount_paise),
        gst_rate=gst_rate,
        gst_paise=gst_paise,
        total_paise=total,
        posted_by=posted_by,
    )
    db.add(charge)
    await db.flush()
    return charge


async def account_charges(
    db: AsyncSession, account_id: UUID, *, uninvoiced_only: bool = False
) -> list[Charge]:
    stmt = select(Charge).where(
        Charge.account_id == account_id, Charge.is_reversed.is_(False)
    )
    if uninvoiced_only:
        stmt = stmt.where(Charge.invoice_id.is_(None))
    stmt = stmt.order_by(Charge.created_at.asc())
    return list((await db.execute(stmt)).scalars().all())


async def account_summary(db: AsyncSession, account_id: UUID) -> dict[str, Any]:
    """Charge / payment / balance totals for an account (all paise)."""
    account = (
        await db.execute(select(BillingAccount).where(BillingAccount.id == account_id))
    ).scalar_one_or_none()
    if account is None:
        raise LookupError("Billing account not found")

    charges = await account_charges(db, account_id)
    charges_total = sum(c.unit_price_paise * c.quantity for c in charges)
    discount_total = sum(c.discount_paise for c in charges)
    tax_total = sum(c.gst_paise for c in charges)
    net_total = sum(c.total_paise for c in charges)

    # All payments on the account (deposits/advances + invoice settlements).
    paid = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.account_id == account_id
            )
        )
    ).scalar_one()
    # Deposits/advances = account-level payments with no invoice (E5).
    deposits = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.account_id == account_id, Payment.invoice_id.is_(None)
            )
        )
    ).scalar_one()

    # Balance = charges − all payments. Deposits are part of ``paid`` (a
    # prepayment), so they are NOT subtracted again — a negative balance
    # means the patient is in credit (e.g. an IPD deposit before charges).
    balance = net_total - int(paid)
    return {
        "account_id": account.id,
        "account_number": account.account_number,
        "status": account.status.value,
        "account_type": account.account_type.value,
        "charges_paise": int(charges_total),
        "discount_paise": int(discount_total),
        "tax_paise": int(tax_total),
        "total_paise": int(net_total),
        "paid_paise": int(paid),
        "advance_paise": int(deposits),
        "balance_paise": int(balance),
        "charge_count": len(charges),
    }


# ── Invoice generation (the single invoice writer) ───────────────────


async def generate_invoice(
    db: AsyncSession,
    account: BillingAccount,
    *,
    invoice_number: str,
    status: InvoiceStatus,
    charges: list[Charge] | None = None,
    mark_paid_paise: int = 0,
    due_date: date | None = None,
    created_by: UUID | None = None,
) -> Invoice:
    """Generate an :class:`Invoice` from an account's (uninvoiced) charges.

    Builds one line item per charge and stamps ``charge.invoice_id`` so a
    charge can never be billed twice. Totals are pure paise sums of the
    charge fields, keeping the invoice and the ledger in lock-step.
    """
    charges = charges if charges is not None else await account_charges(
        db, account.id, uninvoiced_only=True
    )

    subtotal = sum(c.unit_price_paise * c.quantity for c in charges)
    discount = sum(c.discount_paise for c in charges)
    tax = sum(c.gst_paise for c in charges)
    total = sum(c.total_paise for c in charges)

    invoice = Invoice(
        patient_id=account.patient_id,
        encounter_id=account.encounter_id,
        appointment_id=account.appointment_id,
        hospital_id=account.hospital_id,
        account_id=account.id,
        status=status,
        subtotal=int(subtotal),
        discount=int(discount),
        tax=int(tax),
        total=int(total),
        amount_paid=int(mark_paid_paise),
        invoice_date=date.today(),
        due_date=due_date,
        invoice_number=invoice_number,
        created_by=created_by,
    )
    db.add(invoice)
    await db.flush()

    for c in charges:
        db.add(InvoiceLineItem(
            invoice_id=invoice.id,
            description=c.description,
            description_hi=c.description_hi,
            category=c.category,
            quantity=c.quantity,
            unit_price=c.unit_price_paise,
            total=c.total_paise,
        ))
        c.invoice_id = invoice.id

    await db.flush()
    return invoice


async def record_payment(
    db: AsyncSession,
    *,
    invoice: Invoice | None,
    account: BillingAccount,
    amount_paise: int,
    method: PaymentMethod,
    reference_no: str | None = None,
    receipt_no: str | None = None,
    recorded_by: UUID | None = None,
    paid_at: datetime | None = None,
) -> Payment:
    """Record a payment against an account.

    ``invoice`` may be ``None`` for an account-level deposit/advance (E5).
    """
    payment = Payment(
        invoice_id=invoice.id if invoice is not None else None,
        account_id=account.id,
        amount=int(amount_paise),
        method=method,
        reference_no=reference_no,
        receipt_no=receipt_no,
        recorded_by=recorded_by,
        paid_at=paid_at or _utcnow(),
    )
    db.add(payment)
    await db.flush()
    return payment

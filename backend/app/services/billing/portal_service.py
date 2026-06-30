"""Billing portal service — staff-facing operational billing (Epic E4).

Sits on top of the E3 accrual core (:mod:`account_service`) and drives the
billing desk: account lists, account detail, **counter collection**,
ad-hoc charge capture, invoice generation, discounts (with role-based
approval limits), basic refunds, a today dashboard, and cashier day-close.

Money is integer paise (E1). Vendor-agnostic (no FastAPI imports); domain
errors map to HTTP in the router.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time
from datetime import date as date_cls
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing_account import (
    BillingAccount,
    BillingAccountStatus,
    BillingAccountType,
    Charge,
    ChargeSource,
)
from app.models.billing_catalog import Payer, Tariff
from app.models.hospital import Hospital
from app.models.invoice import Invoice, InvoiceStatus, LineItemCategory, Payment, PaymentMethod
from app.models.patient import Patient
from app.models.user import User
from app.services.billing import account_service, package_service

log = structlog.get_logger()

# Per-role discount approval ceilings (paise). admin = unlimited (absent key).
DISCOUNT_LIMITS_PAISE: dict[str, int] = {
    "cashier": 50_000,        # ₹500
    "billing_exec": 500_000,  # ₹5,000
    "finance": 5_000_000,     # ₹50,000
}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _day_bounds(on: date_cls) -> tuple[datetime, datetime]:
    start = datetime.combine(on, time.min, tzinfo=UTC)
    end = datetime.combine(on, time.max, tzinfo=UTC)
    return start, end


def _invoice_number() -> str:
    return f"INV-{_utcnow():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def _receipt_number() -> str:
    return f"RCP-{_utcnow():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def _coerce_method(method: str) -> PaymentMethod:
    try:
        return PaymentMethod(method)
    except ValueError as exc:
        raise ValueError("Invalid payment method.") from exc


# ── Accounts: list + detail ──────────────────────────────────────────


async def list_accounts(
    db: AsyncSession,
    *,
    status: str | None = None,
    hospital_id: UUID | None = None,
    q: str | None = None,
    page: int = 1,
    size: int = 20,
) -> list[dict[str, Any]]:
    """Billing accounts with patient name + balance, newest first."""
    stmt = (
        select(BillingAccount, Patient.full_name)
        .join(Patient, BillingAccount.patient_id == Patient.id)
    )
    if status:
        stmt = stmt.where(BillingAccount.status == status)
    if hospital_id is not None:
        stmt = stmt.where(BillingAccount.hospital_id == hospital_id)
    if q:
        stmt = stmt.where(Patient.full_name.ilike(f"%{q.strip()}%"))
    stmt = stmt.order_by(BillingAccount.created_at.desc()).offset((page - 1) * size).limit(size)
    rows = (await db.execute(stmt)).all()

    account_ids = [a.id for a, _ in rows]
    charges_by_acct: dict[UUID, int] = {}
    paid_by_acct: dict[UUID, int] = {}
    if account_ids:
        for acct_id, total in (
            await db.execute(
                select(Charge.account_id, func.coalesce(func.sum(Charge.total_paise), 0))
                .where(Charge.account_id.in_(account_ids), Charge.is_reversed.is_(False))
                .group_by(Charge.account_id)
            )
        ).all():
            charges_by_acct[acct_id] = int(total)
        for acct_id, total in (
            await db.execute(
                select(Payment.account_id, func.coalesce(func.sum(Payment.amount), 0))
                .where(Payment.account_id.in_(account_ids))
                .group_by(Payment.account_id)
            )
        ).all():
            paid_by_acct[acct_id] = int(total)

    out = []
    for acct, patient_name in rows:
        charges = charges_by_acct.get(acct.id, 0)
        paid = paid_by_acct.get(acct.id, 0)
        out.append({
            "account_id": acct.id,
            "account_number": acct.account_number,
            "patient_name": patient_name,
            "status": acct.status.value,
            "account_type": acct.account_type.value,
            "total_paise": charges,
            "paid_paise": paid,
            "advance_paise": int(acct.advance_paise),
            "balance_paise": charges - paid - int(acct.advance_paise),
            "created_at": acct.created_at,
        })
    return out


async def account_detail(db: AsyncSession, account_id: UUID) -> dict[str, Any]:
    """Full account view: header + charges + payments + summary."""
    account = (
        await db.execute(select(BillingAccount).where(BillingAccount.id == account_id))
    ).scalar_one_or_none()
    if account is None:
        raise LookupError("Billing account not found")

    patient_name = (
        await db.execute(select(Patient.full_name).where(Patient.id == account.patient_id))
    ).scalar_one_or_none()
    payer_name = None
    if account.payer_id is not None:
        payer_name = (
            await db.execute(select(Payer.name).where(Payer.id == account.payer_id))
        ).scalar_one_or_none()
    hospital_name = None
    if account.hospital_id is not None:
        hospital_name = (
            await db.execute(select(Hospital.name_en).where(Hospital.id == account.hospital_id))
        ).scalar_one_or_none()

    charges = await account_service.account_charges(db, account_id)
    payments = (
        await db.execute(
            select(Payment).where(Payment.account_id == account_id).order_by(Payment.paid_at.desc())
        )
    ).scalars().all()
    summary = await account_service.account_summary(db, account_id)

    return {
        "account_id": account.id,
        "account_number": account.account_number,
        "patient_id": account.patient_id,
        "patient_name": patient_name,
        "payer_name": payer_name,
        "hospital_name": hospital_name,
        "status": account.status.value,
        "account_type": account.account_type.value,
        "admitted_at": account.admitted_at,
        "discharged_at": account.discharged_at,
        "summary": summary,
        "charges": [
            {
                "id": c.id, "description": c.description, "category": c.category.value,
                "source": c.source.value, "quantity": c.quantity,
                "unit_price_paise": c.unit_price_paise, "discount_paise": c.discount_paise,
                "gst_paise": c.gst_paise, "total_paise": c.total_paise,
                "invoiced": c.invoice_id is not None, "posted_at": c.created_at,
            }
            for c in charges
        ],
        "payments": [
            {
                "id": p.id, "amount_paise": p.amount, "method": p.method.value,
                "reference_no": p.reference_no, "receipt_no": p.receipt_no,
                "paid_at": p.paid_at,
            }
            for p in payments
        ],
    }


# ── Charge capture / invoice / collection ────────────────────────────


async def add_charge(
    db: AsyncSession,
    account_id: UUID,
    *,
    description: str,
    category: str,
    quantity: int = 1,
    tariff_id: UUID | None = None,
    unit_price_paise: int | None = None,
    gst_rate: float | None = None,
    is_taxable: bool | None = None,
    discount_paise: int = 0,
    posted_by: UUID | None = None,
) -> dict[str, Any]:
    """Post an ad-hoc or tariff-priced charge to an account (manual entry)."""
    account = await _load_open_account(db, account_id)
    try:
        cat = LineItemCategory(category)
    except ValueError as exc:
        raise ValueError(f"Invalid charge category: {category!r}") from exc

    await account_service.post_charge(
        db, account,
        source=ChargeSource.manual, category=cat,
        description=description, quantity=quantity,
        tariff_id=tariff_id, unit_price_paise=unit_price_paise,
        gst_rate=gst_rate, is_taxable=is_taxable,
        discount_paise=discount_paise, posted_by=posted_by,
    )
    await db.commit()
    return await account_service.account_summary(db, account_id)


async def generate_account_invoice(
    db: AsyncSession, account_id: UUID, *, created_by: UUID | None = None
) -> Invoice:
    """Generate an invoice from the account's uninvoiced charges."""
    account = await _load_open_account(db, account_id)
    charges = await account_service.account_charges(db, account_id, uninvoiced_only=True)
    if not charges:
        raise ValueError("No uninvoiced charges to bill.")
    invoice = await account_service.generate_invoice(
        db, account, invoice_number=_invoice_number(),
        status=InvoiceStatus.unpaid, charges=charges, created_by=created_by,
    )
    await db.commit()
    return invoice


async def collect_payment(
    db: AsyncSession,
    account_id: UUID,
    *,
    amount_paise: int,
    method: str,
    recorded_by: UUID | None = None,
    reference_no: str | None = None,
) -> dict[str, Any]:
    """Counter collection: bill any uninvoiced charges, then take a payment.

    Auto-generates an invoice over uninvoiced charges (so a cashier can
    collect in one step), records the payment, and advances the target
    invoice's ``amount_paid`` / status. Returns a printable receipt payload.
    """
    if amount_paise <= 0:
        raise ValueError("Payment amount must be positive.")
    method_enum = _coerce_method(method)
    account = await _load_open_account(db, account_id)

    # Bill any pending charges so the payment has an invoice to settle.
    uninvoiced = await account_service.account_charges(db, account_id, uninvoiced_only=True)
    invoice: Invoice | None = None
    if uninvoiced:
        invoice = await account_service.generate_invoice(
            db, account, invoice_number=_invoice_number(),
            status=InvoiceStatus.unpaid, charges=uninvoiced, created_by=recorded_by,
        )
    else:
        invoice = (
            await db.execute(
                select(Invoice)
                .where(Invoice.account_id == account_id, Invoice.total > Invoice.amount_paid)
                .order_by(Invoice.invoice_date.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    if invoice is None:
        raise ValueError("Nothing to collect — no outstanding invoice on this account.")

    receipt_no = _receipt_number()
    await account_service.record_payment(
        db, invoice=invoice, account=account, amount_paise=amount_paise,
        method=method_enum, reference_no=reference_no, receipt_no=receipt_no,
        recorded_by=recorded_by,
    )
    invoice.amount_paid = int(invoice.amount_paid) + int(amount_paise)
    invoice.status = (
        InvoiceStatus.paid if invoice.amount_paid >= invoice.total else InvoiceStatus.partial
    )
    await db.commit()

    summary = await account_service.account_summary(db, account_id)
    return {
        "receipt_no": receipt_no,
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "amount_paise": int(amount_paise),
        "method": method_enum.value,
        "invoice_total_paise": int(invoice.total),
        "invoice_paid_paise": int(invoice.amount_paid),
        "balance_paise": summary["balance_paise"],
    }


# ── Discounts + refunds (basic — negative charge / negative payment) ──


async def apply_discount(
    db: AsyncSession,
    account_id: UUID,
    *,
    amount_paise: int,
    reason: str,
    role: str,
    posted_by: UUID | None = None,
) -> dict[str, Any]:
    """Apply a discount as a negative charge, gated by a per-role ceiling."""
    if amount_paise <= 0:
        raise ValueError("Discount amount must be positive.")
    limit = DISCOUNT_LIMITS_PAISE.get(role)  # None ⇒ admin/unlimited
    if limit is not None and amount_paise > limit:
        raise PermissionError(
            f"Discount exceeds your approval limit (₹{limit // 100:,}). "
            "A higher authority must approve it."
        )
    account = await _load_open_account(db, account_id)
    await account_service.post_charge(
        db, account,
        source=ChargeSource.manual, category=LineItemCategory.other,
        description=f"Discount — {reason}".strip(" —"),
        quantity=1, unit_price_paise=-int(amount_paise), is_taxable=False,
        posted_by=posted_by,
    )
    await db.commit()
    log.info("billing_discount_applied", account_id=str(account_id), paise=amount_paise, role=role)
    return await account_service.account_summary(db, account_id)


async def record_refund(
    db: AsyncSession,
    account_id: UUID,
    *,
    amount_paise: int,
    method: str,
    reason: str,
    recorded_by: UUID | None = None,
) -> dict[str, Any]:
    """Record a refund as a negative payment against the latest invoice."""
    if amount_paise <= 0:
        raise ValueError("Refund amount must be positive.")
    method_enum = _coerce_method(method)
    account = await _load_open_account(db, account_id)
    invoice = (
        await db.execute(
            select(Invoice)
            .where(Invoice.account_id == account_id)
            .order_by(Invoice.invoice_date.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if invoice is None:
        raise ValueError("No invoice to refund against on this account.")

    await account_service.record_payment(
        db, invoice=invoice, account=account, amount_paise=-int(amount_paise),
        method=method_enum, reference_no=f"REFUND: {reason}"[:50],
        receipt_no=_receipt_number(), recorded_by=recorded_by,
    )
    invoice.amount_paid = max(0, int(invoice.amount_paid) - int(amount_paise))
    invoice.status = (
        InvoiceStatus.paid if invoice.amount_paid >= invoice.total
        else (InvoiceStatus.partial if invoice.amount_paid > 0 else InvoiceStatus.unpaid)
    )
    await db.commit()
    log.info("billing_refund_recorded", account_id=str(account_id), paise=amount_paise)
    return await account_service.account_summary(db, account_id)


# ── Dashboard + day-close ────────────────────────────────────────────


async def dashboard(
    db: AsyncSession, *, hospital_id: UUID | None = None, on: date_cls | None = None
) -> dict[str, Any]:
    """Today's collection KPIs + outstanding across open accounts."""
    on = on or date_cls.today()
    start, end = _day_bounds(on)

    pay_stmt = select(
        Payment.method, func.coalesce(func.sum(Payment.amount), 0), func.count()
    ).where(Payment.paid_at >= start, Payment.paid_at <= end)
    if hospital_id is not None:
        pay_stmt = pay_stmt.join(
            BillingAccount, Payment.account_id == BillingAccount.id
        ).where(BillingAccount.hospital_id == hospital_id)
    pay_rows = (await db.execute(pay_stmt.group_by(Payment.method))).all()

    by_method = {m.value: 0 for m in PaymentMethod}
    collected = 0
    refunded = 0
    txn_count = 0
    for method, total, count in pay_rows:
        key = method.value if hasattr(method, "value") else str(method)
        by_method[key] = int(total)
        txn_count += int(count)
        if int(total) >= 0:
            collected += int(total)
        else:
            refunded += -int(total)

    open_filter = [BillingAccount.status == BillingAccountStatus.open]
    if hospital_id is not None:
        open_filter.append(BillingAccount.hospital_id == hospital_id)

    open_count = (
        await db.execute(select(func.count()).select_from(BillingAccount).where(*open_filter))
    ).scalar_one()
    charges_open = (
        await db.execute(
            select(func.coalesce(func.sum(Charge.total_paise), 0))
            .select_from(Charge)
            .join(BillingAccount, Charge.account_id == BillingAccount.id)
            .where(Charge.is_reversed.is_(False), *open_filter)
        )
    ).scalar_one()
    paid_open = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount), 0))
            .select_from(Payment)
            .join(BillingAccount, Payment.account_id == BillingAccount.id)
            .where(*open_filter)
        )
    ).scalar_one()
    advance_open = (
        await db.execute(
            select(func.coalesce(func.sum(BillingAccount.advance_paise), 0)).where(*open_filter)
        )
    ).scalar_one()

    # 7-day net-collection trend (oldest → newest) for the dashboard sparkline.
    # Day-bounded sums keep it portable across SQLite/Postgres.
    from datetime import timedelta
    trend: list[dict[str, Any]] = []
    for delta in range(6, -1, -1):
        day = on - timedelta(days=delta)
        d_start, d_end = _day_bounds(day)
        t_stmt = select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.paid_at >= d_start, Payment.paid_at <= d_end
        )
        if hospital_id is not None:
            t_stmt = t_stmt.join(
                BillingAccount, Payment.account_id == BillingAccount.id
            ).where(BillingAccount.hospital_id == hospital_id)
        day_total = (await db.execute(t_stmt)).scalar_one()
        trend.append({"date": day.isoformat(), "net_paise": int(day_total)})

    return {
        "date": on.isoformat(),
        "collected_paise": collected,
        "refunded_paise": refunded,
        "net_paise": collected - refunded,
        "by_method": by_method,
        "transaction_count": txn_count,
        "open_accounts": int(open_count),
        "outstanding_paise": int(charges_open) - int(paid_open) - int(advance_open),
        "trend": trend,
    }


async def day_close(
    db: AsyncSession, *, on: date_cls | None = None, hospital_id: UUID | None = None
) -> dict[str, Any]:
    """Cashier day-close: collections grouped by method for a date."""
    on = on or date_cls.today()
    start, end = _day_bounds(on)
    stmt = select(
        Payment.method, func.coalesce(func.sum(Payment.amount), 0), func.count()
    ).where(Payment.paid_at >= start, Payment.paid_at <= end)
    if hospital_id is not None:
        stmt = stmt.join(BillingAccount, Payment.account_id == BillingAccount.id).where(
            BillingAccount.hospital_id == hospital_id
        )
    rows = (await db.execute(stmt.group_by(Payment.method))).all()

    lines = []
    grand_total = 0
    grand_count = 0
    for method, total, count in rows:
        key = method.value if hasattr(method, "value") else str(method)
        lines.append({"method": key, "amount_paise": int(total), "count": int(count)})
        grand_total += int(total)
        grand_count += int(count)
    return {
        "date": on.isoformat(),
        "lines": lines,
        "total_paise": grand_total,
        "transaction_count": grand_count,
    }


# ── IPD: admission, advances, packages, discharge (E5) ───────────────


async def open_ipd_account(
    db: AsyncSession,
    patient_id: UUID,
    *,
    hospital_id: UUID | None = None,
    payer_id: UUID | None = None,
    created_by: UUID | None = None,
) -> dict[str, Any]:
    """Open a fresh IPD accrual account for an admitted patient."""
    account = await account_service.get_or_create_account(
        db, patient_id,
        hospital_id=hospital_id, payer_id=payer_id,
        account_type=BillingAccountType.ipd, admitted_at=_utcnow(),
        created_by=created_by,
    )
    await db.commit()
    return await account_detail(db, account.id)


async def collect_advance(
    db: AsyncSession,
    account_id: UUID,
    *,
    amount_paise: int,
    method: str,
    recorded_by: UUID | None = None,
) -> dict[str, Any]:
    """Collect a deposit/advance — an account-level payment with no invoice."""
    if amount_paise <= 0:
        raise ValueError("Advance amount must be positive.")
    method_enum = _coerce_method(method)
    account = await _load_open_account(db, account_id)
    await account_service.record_payment(
        db, invoice=None, account=account, amount_paise=amount_paise,
        method=method_enum, reference_no="ADVANCE", receipt_no=_receipt_number(),
        recorded_by=recorded_by,
    )
    await db.commit()
    return await account_service.account_summary(db, account_id)


async def apply_package(
    db: AsyncSession, account_id: UUID, package_id: UUID, *, posted_by: UUID | None = None
) -> dict[str, Any]:
    """Apply a fixed-price package to an account (posts one package charge)."""
    account = await _load_open_account(db, account_id)
    return await package_service.apply_package(db, account, package_id, posted_by=posted_by)


async def discharge_account(
    db: AsyncSession, account_id: UUID, *, created_by: UUID | None = None
) -> dict[str, Any]:
    """Final settlement: bill remaining charges, finalise + stamp discharge.

    Collecting the outstanding balance is a separate ``collect`` call; this
    closes the accrual and freezes further charges.
    """
    account = await _load_open_account(db, account_id)
    charges = await account_service.account_charges(db, account_id, uninvoiced_only=True)
    if charges:
        await account_service.generate_invoice(
            db, account, invoice_number=_invoice_number(),
            status=InvoiceStatus.unpaid, charges=charges, created_by=created_by,
        )
    account.status = BillingAccountStatus.finalised
    account.discharged_at = _utcnow()
    await db.commit()
    return await account_detail(db, account_id)


# ── Pickers (catalogue / packages / patients) for the desk ───────────


async def list_active_tariffs(db: AsyncSession, *, q: str | None = None) -> list[dict[str, Any]]:
    """Active tariffs for the charge picker (billing-staff scoped)."""
    stmt = select(Tariff).where(Tariff.is_active.is_(True))
    if q:
        pat = f"%{q.strip()}%"
        stmt = stmt.where(or_(Tariff.name_en.ilike(pat), Tariff.code.ilike(pat)))
    stmt = stmt.order_by(Tariff.category, Tariff.name_en).limit(100)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": tf.id, "code": tf.code, "name_en": tf.name_en,
            "category": tf.category.value, "base_price_paise": tf.base_price_paise,
            "gst_rate": tf.gst_rate, "is_taxable": tf.is_taxable,
        }
        for tf in rows
    ]


async def list_payers(db: AsyncSession) -> list[dict[str, Any]]:
    """Active payers for the claim/payer picker (billing-staff scoped)."""
    rows = (
        await db.execute(select(Payer).where(Payer.is_active.is_(True)).order_by(Payer.name))
    ).scalars().all()
    return [{"id": p.id, "code": p.code, "name": p.name, "type": p.type.value} for p in rows]


async def list_packages(db: AsyncSession) -> list[dict[str, Any]]:
    pkgs = await package_service.list_packages(db)
    return [
        {
            "id": p.id, "code": p.code, "name_en": p.name_en,
            "category": p.category.value, "price_paise": p.price_paise,
        }
        for p in pkgs
    ]


async def search_patients(db: AsyncSession, q: str, *, limit: int = 20) -> list[dict[str, Any]]:
    """Patient lookup for opening an IPD account (name or phone)."""
    term = (q or "").strip()
    if len(term) < 2:
        return []
    rows = (
        await db.execute(
            select(Patient, User)
            .outerjoin(User, Patient.user_id == User.id)
            .where(or_(Patient.full_name.ilike(f"%{term}%"), User.mobile.ilike(f"%{term}%")))
            .order_by(Patient.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        {"id": str(p.id), "name": p.full_name, "phone": (u.mobile if u else None)}
        for p, u in rows
    ]


# ── Helpers ──────────────────────────────────────────────────────────


async def _load_open_account(db: AsyncSession, account_id: UUID) -> BillingAccount:
    account = (
        await db.execute(select(BillingAccount).where(BillingAccount.id == account_id))
    ).scalar_one_or_none()
    if account is None:
        raise LookupError("Billing account not found")
    if account.status == BillingAccountStatus.cancelled:
        raise ValueError("This account is cancelled.")
    return account

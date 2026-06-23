"""Seed synthetic cross-domain data + a leadership login for the analytics MVP demo.

Run AFTER ``alembic upgrade head``:

    cd backend && python -m scripts.seed_analytics_demo

Creates (idempotent — skips if the demo login already exists):
  - 3 branches (Kanpur / Lucknow / Gorakhpur)
  - Operations metrics (bed/ICU occupancy, OPD, surgeries, wait, ER) + department loads
  - Invoices (billed vs. collected) for the Billing domain
  - Departments + employees (active/inactive) for the HR domain
  - Specialties + doctors (active panel) for the Doctors domain
  - Patients with synthetic demographics (age/gender/branch) for the Patients domain
  - Inventory portal items + stores + supply batches (incl. low-stock /
    near-expiry) for the Inventory domain
  - A ``leadership_analytics`` staff login:
        username: leadership@regencyhealth.co.in   password: demo1234

All data is SYNTHETIC — no real PHI. The analytics platform's fail-closed guard
only permits the OpenAI dev path against synthetic/SQLite data anyway.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.doctor import Doctor
from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType
from app.models.hospital import Hospital
from app.models.inventory_portal import (
    InventoryItem,
    ItemCategory,
    ItemStatus,
    Store,
    StoreType,
    SupplyBatch,
    SupplyBatchStatus,
    UnitOfMeasure,
)
from app.models.invoice import Invoice, InvoiceStatus
from app.models.operations_metric import (
    AlertLevel,
    DepartmentLoad,
    OperationsMetric,
    TrendDirection,
)
from app.models.patient import Gender, Patient
from app.models.specialty import Specialty
from app.models.user import User, UserRole
from app.services.auth_service import hash_password

DEMO_EMAIL = "leadership@regencyhealth.co.in"
DEMO_PASSWORD = "demo1234"  # noqa: S105 — documented demo credential, synthetic data only

# (city, name, bed%, icu%, opd, surgeries, wait_min, er%, invoiced, collected, headcount)
_BRANCHES = [
    ("Kanpur", "Regency Kanpur", 82, 75, 145, 8, 38, 68, 1_200_000, 980_000, 6),
    ("Lucknow", "Regency Lucknow", 91, 83, 210, 12, 45, 74, 1_650_000, 1_400_000, 9),
    ("Gorakhpur", "Regency Gorakhpur", 68, 60, 98, 5, 30, 55, 720_000, 690_000, 4),
]

_METRIC_FIELDS = [
    ("bed_occupancy", "%", 2),
    ("icu_occupancy", "%", 3),
    ("opd_today", "patients", 4),
    ("surgery_today", "cases", 5),
    ("avg_wait_time", "min", 6),
    ("er_load", "%", 7),
]
_DEPARTMENTS = ["Cardiology", "Neurology", "Orthopedics", "General Medicine", "Emergency"]

# ── Clinical domains (Doctors / Patients / Inventory) — synthetic, no real PHI ──
# (name_en, name_hi, slug)
_SPECIALTIES = [
    ("Cardiology", "हृदय रोग", "cardiology"),
    ("Orthopedics", "अस्थि रोग", "orthopedics"),
    ("Neurology", "तंत्रिका रोग", "neurology"),
    ("Pediatrics", "बाल रोग", "pediatrics"),
    ("General Medicine", "सामान्य चिकित्सा", "general-medicine"),
    ("Gynecology", "स्त्री रोग", "gynecology"),
]

# Inventory PORTAL items (the tables the /inventory portal writes to).
# (item_code, name_en, category, uom, reorder_point, unit_cost_paise)
_ITEMS = [
    ("INV-GLOVE", "Nitrile Gloves (M)", ItemCategory.ppe, UnitOfMeasure.box, 400, 25000),
    ("INV-SYR5", "Syringe 5ml", ItemCategory.consumable, UnitOfMeasure.piece, 600, 300),
    ("INV-IVSET", "IV Infusion Set", ItemCategory.consumable, UnitOfMeasure.piece, 300, 1800),
    ("INV-GAUZE", "Sterile Gauze Pad", ItemCategory.surgical, UnitOfMeasure.pack, 500, 1200),
    ("INV-MASK", "Surgical Mask 3-ply", ItemCategory.ppe, UnitOfMeasure.box, 350, 18000),
    ("INV-SUTURE", "Suture 3-0", ItemCategory.surgical, UnitOfMeasure.piece, 200, 4500),
    ("INV-CANNULA", "IV Cannula 20G", ItemCategory.consumable, UnitOfMeasure.piece, 400, 900),
    ("INV-REAGENT", "CBC Reagent Kit", ItemCategory.reagent, UnitOfMeasure.vial, 120, 65000),
]

# Per-branch synthetic volumes (index aligns with _BRANCHES order).
_DOCTOR_COUNT = [9, 12, 6]
_PATIENT_COUNT = [60, 85, 40]

# Deterministic patient age spread (years) cycled per branch.
_AGE_CYCLE = [4, 9, 14, 22, 28, 33, 39, 45, 51, 58, 63, 67, 72, 79, 84, 31, 26, 47]
_GENDER_CYCLE = [
    Gender.male, Gender.female, Gender.female, Gender.other, Gender.male, Gender.female,
]


async def _exists(db: AsyncSession, model: type) -> bool:
    """True if the table already has at least one row."""
    return (await db.execute(select(model).limit(1))).first() is not None


async def _has_rows(db: AsyncSession, stmt: Select[Any]) -> bool:
    """True if the (marker) query matches at least one row.

    Used to detect whether *our* demo rows are already present, so the seed
    back-fills demo data even when the table already holds unrelated rows
    (e.g. a handful of real patients) — but never duplicates on re-run.
    """
    return (await db.execute(stmt.limit(1))).first() is not None


async def _ensure_branches(db: AsyncSession) -> list[Hospital]:
    """Get-or-reuse a hospital per branch city; return them aligned to ``_BRANCHES``.

    Matching by *city* (not slug) reuses an existing branch when the DB already
    has one, so demo doctors/patients/inventory attach to the real hospital and
    the per-branch joins stay 1:1 (no duplicate-city double counting).
    """
    hospitals: list[Hospital] = []
    for row in _BRANCHES:
        city, name = row[0], row[1]
        slug = name.lower().replace(" ", "-")
        hosp = (
            await db.execute(select(Hospital).where(Hospital.city == city))
        ).scalars().first()
        if hosp is None:
            hosp = Hospital(
                name_en=name, name_hi=name, slug=slug, city=city,
                phone="0512-000000", emergency_phone="0512-308111",
                total_beds=200, icu_beds=20, nabh_accredited=True,
            )
            db.add(hosp)
            await db.flush()
        hospitals.append(hosp)
    return hospitals


async def _ensure_ops_billing_hr(db: AsyncSession, hospitals: list[Hospital]) -> None:
    """Seed Operations + Billing + HR once (skipped if metrics already exist).

    Runs AFTER patients are seeded so the demo invoice references a real patient
    (invoices.patient_id is NOT NULL with an FK — Postgres enforces it, SQLite
    does not, which is why this previously failed only on Postgres).
    """
    if await _exists(db, OperationsMetric):
        return
    # A real patient to satisfy the invoice FK (billing metrics only SUM amounts;
    # which patient is irrelevant). None only if the DB has zero patients.
    pat_id = (await db.execute(select(Patient.id).limit(1))).scalar()
    for hosp, row in zip(hospitals, _BRANCHES, strict=True):
        city = row[0]
        invoiced, collected, headcount = row[8], row[9], row[10]
        for metric_type, unit, idx in _METRIC_FIELDS:
            db.add(
                OperationsMetric(
                    hospital_id=hosp.id, metric_type=metric_type,
                    value_current=Decimal(str(row[idx])), unit=unit,
                    trend_direction=TrendDirection.stable, trend_value=Decimal("0"),
                    alert_level=AlertLevel.ok,
                )
            )
        for i, dept in enumerate(_DEPARTMENTS):
            db.add(
                DepartmentLoad(
                    hospital_id=hosp.id, department_name=dept, load_percent=90 - i * 7
                )
            )
        if pat_id is not None:
            db.add(
                Invoice(
                    patient_id=pat_id, hospital_id=hosp.id, status=InvoiceStatus.partial,
                    total=invoiced, amount_paid=collected, invoice_date=date.today(),
                )
            )
        dept_rows = []
        for dname in _DEPARTMENTS[:3]:
            d = Department(hospital_id=hosp.id, name_en=dname)
            db.add(d)
            dept_rows.append(d)
        await db.flush()
        for i in range(headcount):
            db.add(
                Employee(
                    hospital_id=hosp.id, department_id=dept_rows[i % len(dept_rows)].id,
                    employee_code=f"{city[:3].upper()}-EMP-{i:03d}",
                    full_name=f"{city} Staff {i}",
                    employment_type=EmploymentType.full_time,
                    status=EmployeeStatus.active, is_active=(i != 0),
                )
            )


async def _ensure_specialties(db: AsyncSession) -> list[Specialty]:
    """Get-or-create the demo specialties (reuse existing rows when present)."""
    out: list[Specialty] = []
    for name_en, name_hi, slug in _SPECIALTIES:
        sp = (
            await db.execute(select(Specialty).where(Specialty.slug == slug))
        ).scalar_one_or_none()
        if sp is None:
            sp = Specialty(name_en=name_en, name_hi=name_hi, slug=slug)
            db.add(sp)
        out.append(sp)
    await db.flush()
    return out


async def _ensure_doctors(
    db: AsyncSession, hospitals: list[Hospital], specialties: list[Specialty]
) -> None:
    """Seed the demo doctor panel once (skipped if our demo doctors exist)."""
    if await _has_rows(db, select(Doctor).where(Doctor.full_name.like("Dr. % Consultant %"))):
        return
    for bi, hosp in enumerate(hospitals):
        city = _BRANCHES[bi][0]
        for i in range(_DOCTOR_COUNT[bi]):
            sp = specialties[i % len(specialties)]
            db.add(
                Doctor(
                    specialty_id=sp.id, hospital_id=hosp.id,
                    full_name=f"Dr. {city} Consultant {i + 1}",
                    qualification="MBBS, MD",
                    experience_years=4 + (i * 3) % 24,
                    rating=Decimal(str(round(4.0 + (i % 10) * 0.1, 1))),
                    total_reviews=20 + i * 7,
                    available_days=["Mon", "Wed", "Fri"],
                    languages=["English", "Hindi"],
                    is_active=(i != 0),
                )
            )


async def _ensure_patients(db: AsyncSession, hospitals: list[Hospital]) -> None:
    """Seed synthetic patient demographics once (skipped if our demo patients exist)."""
    if await _has_rows(db, select(Patient).where(Patient.full_name.like("% Patient %"))):
        return
    for bi, _hosp in enumerate(hospitals):
        city = _BRANCHES[bi][0]
        for j in range(_PATIENT_COUNT[bi]):
            age = _AGE_CYCLE[(j + bi) % len(_AGE_CYCLE)]
            dob = date.today() - timedelta(days=age * 365 + (j % 300))
            created = datetime.now(UTC) - timedelta(days=(j * 4) % 210)
            db.add(
                Patient(
                    full_name=f"{city} Patient {j + 1}",
                    date_of_birth=dob,
                    gender=_GENDER_CYCLE[(j + bi) % len(_GENDER_CYCLE)],
                    city=city, created_at=created,
                )
            )


async def _ensure_inventory(db: AsyncSession, hospitals: list[Hospital]) -> None:
    """Seed Inventory PORTAL items + stores + supply batches once.

    Writes the same tables the /inventory portal uses (inventory_items /
    inventory_stores / inventory_supply_batches), so the chatbot's Inventory
    answers reflect live portal stock. Skipped if our demo items already exist.
    """
    if await _has_rows(db, select(InventoryItem).where(InventoryItem.item_code.like("INV-%"))):
        return
    # Item master (shared across branches).
    items: list[InventoryItem] = []
    for code, name_en, category, uom, reorder, _cost in _ITEMS:
        item = InventoryItem(
            item_code=code, name_en=name_en, category=category, uom=uom,
            reorder_point=reorder, status=ItemStatus.active,
        )
        db.add(item)
        items.append(item)
    await db.flush()

    for bi, hosp in enumerate(hospitals):
        city = _BRANCHES[bi][0]
        store = Store(
            hospital_id=hosp.id, code=f"{city[:3].upper()}-CENTRAL",
            name_en=f"{city} Central Store", store_type=StoreType.central,
        )
        db.add(store)
        await db.flush()
        for k, (_code, _n, _cat, _u, _reorder, cost) in enumerate(_ITEMS):
            # Item 0 is deliberately below reorder (low-stock demo); item 1 has
            # a near-expiry batch (expiry alert demo).
            qty = 50 if k == 0 else 200 + (k * 40) + bi * 25
            days_to_expiry = 45 if k == 1 else 240 + k * 30
            db.add(
                SupplyBatch(
                    item_id=items[k].id, store_id=store.id,
                    batch_number=f"{city[:3].upper()}-SB{k:02d}",
                    expiry_date=date.today() + timedelta(days=days_to_expiry),
                    quantity_available=qty, cost_price_paise=cost,
                    status=SupplyBatchStatus.active,
                    received_at=datetime.now(UTC),
                )
            )


async def _ensure_login(db: AsyncSession) -> None:
    """Create the leadership_analytics demo login if absent."""
    existing = (
        await db.execute(select(User).where(User.email == DEMO_EMAIL))
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            User(
                email=DEMO_EMAIL, role=UserRole.leadership_analytics,
                is_active=True, password_hash=hash_password(DEMO_PASSWORD),
            )
        )


async def _seed() -> None:
    """Idempotent, per-domain back-filling seed.

    Re-runnable: each domain is seeded only if its table is empty, so running
    this on an existing demo DB *back-fills* the Patients / Doctors / Inventory
    domains (the earlier version early-exited on the demo login and never added
    them). Every chatbot answer is then a live query against these real tables.
    """
    async with AsyncSessionLocal() as db:
        hospitals = await _ensure_branches(db)
        specialties = await _ensure_specialties(db)
        await _ensure_patients(db, hospitals)        # before billing (invoice FK)
        await _ensure_doctors(db, hospitals, specialties)
        await _ensure_inventory(db, hospitals)
        await _ensure_ops_billing_hr(db, hospitals)
        await _ensure_login(db)
        await db.commit()

    print(
        "✓ Seeded/verified synthetic Operations + Billing + HR + Patients + "
        "Doctors + Inventory data across 3 branches (idempotent back-fill)."
    )
    print(f"✓ Leadership login → username: {DEMO_EMAIL}  password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(_seed())

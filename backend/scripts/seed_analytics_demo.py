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
  - Drug master + inventory batches (incl. low-stock / near-expiry) for the Inventory domain
  - A ``leadership_analytics`` staff login:
        username: leadership@regencyhealth.co.in   password: demo1234

All data is SYNTHETIC — no real PHI. The analytics platform's fail-closed guard
only permits the OpenAI dev path against synthetic/SQLite data anyway.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.doctor import Doctor
from app.models.drug import ControlledSchedule, DrugForm, DrugMaster
from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType
from app.models.inventory import BatchStatus, InventoryBatch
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

# (drug_code, name_en, generic, strength, form, therapeutic_class,
#  mrp_paise, cost_paise, reorder_point)
_DRUGS = [
    ("MED-AML5", "Amlodipine 5mg", "Amlodipine", "5mg", DrugForm.tablet,
     "Antihypertensive", 1200, 700, 400),
    ("MED-ATR10", "Atorvastatin 10mg", "Atorvastatin", "10mg", DrugForm.tablet,
     "Statin", 1800, 1100, 400),
    ("MED-MET500", "Metformin 500mg", "Metformin", "500mg", DrugForm.tablet,
     "Antidiabetic", 900, 500, 600),
    ("MED-PCM650", "Paracetamol 650mg", "Paracetamol", "650mg", DrugForm.tablet,
     "Analgesic", 600, 300, 800),
    ("MED-AMOX", "Amoxicillin 500mg", "Amoxicillin", "500mg", DrugForm.capsule,
     "Antibiotic", 2400, 1500, 500),
    ("MED-PAN40", "Pantoprazole 40mg", "Pantoprazole", "40mg", DrugForm.tablet,
     "PPI", 1500, 900, 350),
    ("MED-INSUL", "Insulin Glargine", "Insulin Glargine", "100IU/ml", DrugForm.injection,
     "Antidiabetic", 28000, 19000, 120),
    ("MED-SALB", "Salbutamol Inhaler", "Salbutamol", "100mcg", DrugForm.inhaler,
     "Bronchodilator", 12000, 8000, 150),
]

# Per-branch synthetic volumes (index aligns with _BRANCHES order).
_DOCTOR_COUNT = [9, 12, 6]
_PATIENT_COUNT = [60, 85, 40]

# Deterministic patient age spread (years) cycled per branch.
_AGE_CYCLE = [4, 9, 14, 22, 28, 33, 39, 45, 51, 58, 63, 67, 72, 79, 84, 31, 26, 47]
_GENDER_CYCLE = [
    Gender.male, Gender.female, Gender.female, Gender.other, Gender.male, Gender.female,
]


async def _seed() -> None:
    async with AsyncSessionLocal() as db:
        existing = (
            await db.execute(select(User).where(User.email == DEMO_EMAIL))
        ).scalar_one_or_none()
        if existing is not None:
            print(f"✓ Demo login already present ({DEMO_EMAIL}) — nothing to do.")
            return

        from app.models.hospital import Hospital

        # Specialties (shared across branches) — created once.
        specialties: list[Specialty] = []
        for name_en, name_hi, slug in _SPECIALTIES:
            sp = Specialty(name_en=name_en, name_hi=name_hi, slug=slug)
            db.add(sp)
            specialties.append(sp)

        # Drug master (shared across branches) — created once.
        drugs: list[DrugMaster] = []
        for code, name_en, generic, strength, form, tclass, mrp, _cost, reorder in _DRUGS:
            dm = DrugMaster(
                drug_code=code, name_en=name_en, generic_name=generic,
                strength=strength, form=form, therapeutic_class=tclass,
                mrp_paise=mrp, reorder_point=reorder,
                controlled_schedule=ControlledSchedule.none,
                requires_prescription=True, allow_duplicate=False,
            )
            db.add(dm)
            drugs.append(dm)
        await db.flush()

        for bi, row in enumerate(_BRANCHES):
            city, name = row[0], row[1]
            invoiced, collected, headcount = row[8], row[9], row[10]
            hosp = Hospital(
                name_en=name, name_hi=name, slug=name.lower().replace(" ", "-"),
                city=city, phone="0512-000000", emergency_phone="0512-308111",
                total_beds=200, icu_beds=20, nabh_accredited=True,
            )
            db.add(hosp)
            await db.flush()

            # Operations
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

            # Billing
            db.add(
                Invoice(
                    patient_id=uuid4(), hospital_id=hosp.id, status=InvoiceStatus.partial,
                    total=invoiced, amount_paid=collected, invoice_date=date.today(),
                )
            )

            # HR — departments + employees (one inactive per branch)
            dept_rows = []
            for dname in _DEPARTMENTS[:3]:
                d = Department(hospital_id=hosp.id, name_en=dname)
                db.add(d)
                dept_rows.append(d)
            await db.flush()
            for i in range(headcount):
                db.add(
                    Employee(
                        hospital_id=hosp.id,
                        department_id=dept_rows[i % len(dept_rows)].id,
                        employee_code=f"{city[:3].upper()}-EMP-{i:03d}",
                        full_name=f"{city} Staff {i}",
                        employment_type=EmploymentType.full_time,
                        status=EmployeeStatus.active,
                        is_active=(i != 0),  # first is inactive, to make headcount realistic
                    )
                )

            # ── Doctors — spread across specialties (one inactive per branch) ──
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
                        is_active=(i != 0),  # first inactive → realistic active panel
                    )
                )

            # ── Patients — aggregate demographics (synthetic, no real PHI) ──
            for j in range(_PATIENT_COUNT[bi]):
                age = _AGE_CYCLE[(j + bi) % len(_AGE_CYCLE)]
                dob = date.today() - timedelta(days=age * 365 + (j % 300))
                created = datetime.now(UTC) - timedelta(days=(j * 4) % 210)
                db.add(
                    Patient(
                        full_name=f"{city} Patient {j + 1}",
                        date_of_birth=dob,
                        gender=_GENDER_CYCLE[(j + bi) % len(_GENDER_CYCLE)],
                        city=city,
                        created_at=created,
                    )
                )

            # ── Inventory — batches per drug (some low-stock / near-expiry) ──
            for k, (_code, _n, _g, _s, _f, _t, _mrp, cost, _reorder) in enumerate(_DRUGS):
                drug = drugs[k]
                # Drug 0 is deliberately below its reorder point (low-stock demo);
                # drug 1 has a near-expiry batch (expiry alert demo).
                qty = 30 if k == 0 else 200 + (k * 40) + bi * 25
                days_to_expiry = 45 if k == 1 else 240 + k * 30
                db.add(
                    InventoryBatch(
                        drug_id=drug.id, hospital_id=hosp.id,
                        batch_number=f"{city[:3].upper()}-B{k:02d}",
                        expiry_date=date.today() + timedelta(days=days_to_expiry),
                        quantity_available=qty,
                        cost_price_paise=cost,
                        mrp_paise=_mrp,
                        status=BatchStatus.active,
                        received_at=datetime.now(UTC),
                    )
                )

        db.add(
            User(
                email=DEMO_EMAIL, role=UserRole.leadership_analytics,
                is_active=True, password_hash=hash_password(DEMO_PASSWORD),
            )
        )
        await db.commit()

    print(
        "✓ Seeded synthetic Operations + Billing + HR + Patients + Doctors + "
        "Inventory data across 3 branches."
    )
    print(f"✓ Leadership login → username: {DEMO_EMAIL}  password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(_seed())

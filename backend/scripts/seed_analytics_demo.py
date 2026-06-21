"""Seed synthetic cross-domain data + a leadership login for the analytics MVP demo.

Run AFTER ``alembic upgrade head``:

    cd backend && python -m scripts.seed_analytics_demo

Creates (idempotent — skips if the demo login already exists):
  - 3 branches (Kanpur / Lucknow / Gorakhpur)
  - Operations metrics (bed/ICU occupancy, OPD, surgeries, wait, ER) + department loads
  - Invoices (billed vs. collected) for the Billing domain
  - Departments + employees (active/inactive) for the HR domain
  - A ``leadership_analytics`` staff login:
        username: leadership@regencyhealth.co.in   password: demo1234

All data is SYNTHETIC — no real PHI. The analytics platform's fail-closed guard
only permits the OpenAI dev path against synthetic/SQLite data anyway.
"""

from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType
from app.models.invoice import Invoice, InvoiceStatus
from app.models.operations_metric import (
    AlertLevel,
    DepartmentLoad,
    OperationsMetric,
    TrendDirection,
)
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


async def _seed() -> None:
    async with AsyncSessionLocal() as db:
        existing = (
            await db.execute(select(User).where(User.email == DEMO_EMAIL))
        ).scalar_one_or_none()
        if existing is not None:
            print(f"✓ Demo login already present ({DEMO_EMAIL}) — nothing to do.")
            return

        from app.models.hospital import Hospital

        for row in _BRANCHES:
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

        db.add(
            User(
                email=DEMO_EMAIL, role=UserRole.leadership_analytics,
                is_active=True, password_hash=hash_password(DEMO_PASSWORD),
            )
        )
        await db.commit()

    print("✓ Seeded synthetic Operations + Billing + HR data across 3 branches.")
    print(f"✓ Leadership login → username: {DEMO_EMAIL}  password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(_seed())

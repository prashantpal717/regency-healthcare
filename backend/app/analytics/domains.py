"""Domain registry — per-domain scope + grounding for the analytics agents.

Each :class:`DomainConfig` defines:

- ``tables`` — the **allow-list** that is the structural isolation boundary.
  The query validator (``app.analytics.validator``) rejects any generated SQL
  that references a table outside this set, so a jailbroken agent is
  *structurally* unable to read another domain's data (build plan §3.1).
- ``schema_context`` — a compact, hand-curated description of the allowed
  tables fed to the LLM to ground SQL generation.
- ``keywords`` — lightweight signals for routing a question to a domain
  (M4: fast-path single-domain classification; M5 adds the planner).
- ``sensitive_columns`` — columns the output filter redacts for aggregate-only
  roles (defence-in-depth for ad-hoc queries; build plan §6.1 #7).

M4 registers **Operations + Billing + HR** — the pilot triad behind the
canonical leadership question (revenue vs. occupancy vs. staffing) and the
cross-domain isolation demo.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DomainConfig:
    """Immutable scope + grounding config for one analytics domain."""

    key: str
    label_en: str
    label_hi: str
    tables: frozenset[str]
    schema_context: str
    keywords: tuple[str, ...]
    sensitive_columns: frozenset[str] = field(default_factory=frozenset)


# ── Operations ────────────────────────────────────────────────────────────────
_OPERATIONS_SCHEMA = """\
Tables (SQLite dialect). Use ONLY these tables.

operations_metrics(hospital_id, metric_type, value_current, value_total, unit,
    trend_direction, trend_value, alert_level, recorded_at)
  - One row per (hospital_id, metric_type). value_current is the numeric value.
  - metric_type is exactly one of:
      'bed_occupancy', 'icu_occupancy', 'opd_today', 'surgery_today',
      'avg_wait_time', 'er_load'.

department_loads(hospital_id, department_name, load_percent, recorded_at)

ai_alerts(hospital_id, alert_level, title, description, is_active,
    generated_at, resolved_at)

hospitals(id, name_en, city, total_beds, icu_beds)
  - Join operations_metrics.hospital_id = hospitals.id. Aggregate operational
    data only — there are no patient rows.
"""

OPERATIONS = DomainConfig(
    key="operations",
    label_en="Operations",
    label_hi="संचालन",
    tables=frozenset({"operations_metrics", "department_loads", "ai_alerts", "hospitals"}),
    schema_context=_OPERATIONS_SCHEMA,
    keywords=(
        "occupancy", "bed", "icu", "opd", "outpatient", "surger", "wait",
        "emergency", "er load", "busiest", "department load", "alert",
        "throughput", "ward", "operational",
    ),
    sensitive_columns=frozenset(),  # aggregate, non-PII
)


# ── Billing & Finance ─────────────────────────────────────────────────────────
_BILLING_SCHEMA = """\
Tables (SQLite dialect). Use ONLY these tables. Financial aggregates only —
never surface individual patient identifiers.

invoices(patient_id, hospital_id, status, subtotal, discount, tax, total,
    amount_paid, invoice_date)
  - status in 'unpaid','partial','paid'. total = amount billed;
    amount_paid = amount collected. Integer amounts.

insurance_claims(payer_id, patient_id, status, claimed_paise, approved_paise,
    settled_paise, disallowed_paise)
  - status in 'eligibility','preauth','submitted','queried','approved',
    'settled','denied'. *_paise are integer paise.

billing_accounts(patient_id, hospital_id, status, account_type, advance_paise)
charges(account_id, unit_price_paise, discount_paise, gst_paise, quantity)
payers(id) ; hospitals(id, name_en, city)
  - Join invoices.hospital_id = hospitals.id for a branch breakdown.
"""

BILLING = DomainConfig(
    key="billing",
    label_en="Billing & Finance",
    label_hi="बिलिंग और वित्त",
    tables=frozenset(
        {
            "invoices", "invoice_line_items", "payments", "billing_accounts",
            "charges", "insurance_claims", "claim_events", "payers",
            "packages", "package_items", "tariffs", "tariff_rates", "rate_plans",
            "hospitals",
        }
    ),
    schema_context=_BILLING_SCHEMA,
    keywords=(
        "revenue", "invoiced", "invoice", "billed", "billing", "collection",
        "collected", "outstanding", "receivable", "claim", "insurance", "tpa",
        "payment", "discount", "finance",
    ),
    sensitive_columns=frozenset(
        {"policy_no", "member_id", "account_number", "invoice_number", "claim_number", "patient_id"}
    ),
)


# ── HR & Workforce ────────────────────────────────────────────────────────────
_HR_SCHEMA = """\
Tables (SQLite dialect). Use ONLY these tables. Workforce aggregates only —
never surface employee PII (names, contact, PAN, salary).

employees(hospital_id, department_id, designation_id, employee_code, full_name,
    is_active, employment_type, status)
  - is_active is boolean. employment_type in full_time/part_time/contract/
    locum/consultant/intern. status in active/probation/on_leave/suspended/exited.

departments(id, name_en, name_hi, is_active)
designations(id, name_en, grade, is_active)
leave_requests(employee_id, status, days, start_date, end_date)
  - status in 'pending','approved', etc.
employee_licenses(employee_id, license_type, status, expires_on)
hospitals(id, name_en, city)
  - Join employees.hospital_id = hospitals.id, employees.department_id =
    departments.id.
"""

HR = DomainConfig(
    key="hr",
    label_en="HR & Workforce",
    label_hi="मानव संसाधन",
    tables=frozenset(
        {
            "employees", "departments", "designations", "leave_requests",
            "leave_types", "leave_balances", "attendance_records",
            "payroll_runs", "payslips", "salary_components", "salary_structures",
            "credentialing_records", "clinical_privileges", "cme_records",
            "employee_licenses", "onboarding_cases", "exit_cases",
            "candidates", "job_requisitions", "hospitals",
        }
    ),
    schema_context=_HR_SCHEMA,
    keywords=(
        "headcount", "staff", "employee", "workforce", "attrition", "leave",
        "payroll", "salary", "credential", "licen", "roster", "hiring",
        "recruit", "designation", "onboard", "manpower",
    ),
    sensitive_columns=frozenset(
        {
            "full_name", "personal_email", "personal_phone", "pan",
            "aadhaar_last4", "bank_account_last4", "bank_ifsc", "uan",
            "esic_number", "date_of_birth", "net_pay", "gross_pay",
        }
    ),
)


# ── Patients (clinical demographics — AGGREGATE-ONLY, DPDP-safe) ──────────────
_PATIENTS_SCHEMA = """\
Tables (SQLite dialect). Use ONLY these tables. Patient analytics are
AGGREGATE-ONLY for leadership — never select or surface an individual patient's
name, ABHA id, address, phone or date of birth. Always GROUP/COUNT/AVG.

patients(id, full_name, date_of_birth, gender, blood_group, city, created_at)
  - gender in 'male','female','other'. city is the branch city
    (Kanpur/Lucknow/Gorakhpur). Derive AGE from date_of_birth with
    CAST((julianday('now') - julianday(date_of_birth)) / 365.25 AS INTEGER) and
    return AGE BANDS, never the raw date_of_birth. created_at is registration time.
hospitals(id, name_en, city)
  - Join patients.city = hospitals.city for a per-branch breakdown.
appointments(patient_id, hospital_id, doctor_id, status, appointment_date)
  - Use only for COUNT-style visit/footfall volume; never join out to names.
"""

PATIENTS = DomainConfig(
    key="patients",
    label_en="Patients",
    label_hi="मरीज़",
    tables=frozenset({"patients", "hospitals", "appointments"}),
    schema_context=_PATIENTS_SCHEMA,
    keywords=(
        "patient", "patients", "demographic", "demographics", "age group",
        "age distribution", "age band", "gender split", "gender distribution",
        "admission", "admitted", "inpatient", "footfall", "registration",
        "registrations", "new patients", "patient volume", "patient base",
    ),
    sensitive_columns=frozenset(
        {
            "full_name", "date_of_birth", "abha_id", "blood_group",
            "address_line1", "address_line2", "landmark", "pincode",
            "emergency_contact", "user_id", "ai_summary",
        }
    ),
)


# ── Doctors (clinical workforce / panel) ──────────────────────────────────────
_DOCTORS_SCHEMA = """\
Tables (SQLite dialect). Use ONLY these tables. Doctor profiles are part of the
public provider directory, so the doctor name may be surfaced; never surface a
doctor's medical registration number or linked user account id.

doctors(id, full_name, specialty_id, hospital_id, qualification,
    experience_years, rating, total_reviews, is_active)
  - is_active = 1 for a doctor on the active panel. rating is 0–5.
specialties(id, name_en, name_hi)
  - Join doctors.specialty_id = specialties.id for a per-specialty breakdown.
hospitals(id, name_en, city)
  - Join doctors.hospital_id = hospitals.id for a per-branch breakdown.
doctor_availability(doctor_id, weekday, is_available)
"""

DOCTORS = DomainConfig(
    key="doctors",
    label_en="Doctors",
    label_hi="चिकित्सक",
    tables=frozenset({"doctors", "specialties", "hospitals", "doctor_availability"}),
    schema_context=_DOCTORS_SCHEMA,
    keywords=(
        "doctor", "doctors", "physician", "physicians", "specialist",
        "specialists", "consultant", "consultants", "clinician", "specialty",
        "specialities", "specialties", "doctor panel", "doctor experience",
        "doctor rating", "doctor availability",
    ),
    sensitive_columns=frozenset({"registration_number", "user_id"}),
)


# ── Inventory (the /inventory PORTAL stock — items + supply batches) ───────────
_INVENTORY_SCHEMA = """\
Tables (SQLite dialect). Use ONLY these tables. Operational stock aggregates
from the Inventory portal. Money is in paise (₹ = paise / 100).

inventory_items(id, item_code, name_en, category, uom, reorder_point,
    default_cost_paise, status)
  - The item master. category in 'consumable','surgical','equipment','reagent',
    'linen','ppe','instrument','implant','stationery','other'. An item is
    "low stock" when its total available quantity is below reorder_point.
inventory_supply_batches(id, item_id, store_id, batch_number, expiry_date,
    quantity_available, quantity_reserved, cost_price_paise, mrp_paise, status)
  - quantity_available is on-hand units. status in 'active','quarantined',
    'expired','recalled','consumed'. Expiry: compare expiry_date to
    date('now','+90 day') for near-expiry stock. Join item_id = inventory_items.id.
inventory_stores(id, hospital_id, code, name_en, store_type)
  - Join inventory_supply_batches.store_id = inventory_stores.id, then
    inventory_stores.hospital_id = hospitals.id for a per-branch breakdown.
hospitals(id, name_en, city)
"""

INVENTORY = DomainConfig(
    key="inventory",
    label_en="Inventory",
    label_hi="इन्वेंटरी",
    tables=frozenset(
        {"inventory_items", "inventory_supply_batches", "inventory_stores", "hospitals"}
    ),
    schema_context=_INVENTORY_SCHEMA,
    keywords=(
        "inventory", "stock", "stock level", "item", "items", "expiry",
        "expiring", "expire", "near expiry", "reorder", "low stock",
        "out of stock", "batch", "batches", "consumable", "supplies",
        "supply", "sku", "stock value", "store",
    ),
    sensitive_columns=frozenset(),  # operational, non-PII
)


#: Active domain registry. Insertion order is the tie-break for classification.
REGISTRY: dict[str, DomainConfig] = {
    OPERATIONS.key: OPERATIONS,
    BILLING.key: BILLING,
    HR.key: HR,
    PATIENTS.key: PATIENTS,
    DOCTORS.key: DOCTORS,
    INVENTORY.key: INVENTORY,
}

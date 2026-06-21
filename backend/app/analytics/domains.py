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


#: Active domain registry. Insertion order is the tie-break for classification.
REGISTRY: dict[str, DomainConfig] = {
    OPERATIONS.key: OPERATIONS,
    BILLING.key: BILLING,
    HR.key: HR,
}

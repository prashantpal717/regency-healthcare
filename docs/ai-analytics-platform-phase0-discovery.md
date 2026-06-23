# AI Analytics Platform — Phase 0: Repo Discovery & Compliance Audit

**Status:** Read-only discovery. No code, schema, data, or dependency was
modified to produce this document.
**Author role:** Senior data-platform architect (discovery audit).
**Date:** 2026-06-21
**Scope of evidence:** `prashantpal717/regency-healthcare` @ branch
`claude/great-bardeen-yjt8yq`. Every claim below is traceable to a file
path in the repo. Where the repo is silent (e.g. cloud region), that is
stated as an open question rather than guessed.

> **Reading guide.** This is the single deliverable for Phase 0. It does
> **not** contain an implementation plan, architecture proposal, or code
> changes — those are Phase 1/2 work and are deliberately omitted. Findings
> that are gaps or risks are *flagged*, not fixed (per the Phase 0 hard
> constraints).

---

## 1. Executive summary

1. **One database, one credential, one ORM session — for all 147 tables.**
   The entire monorepo shares a single SQLAlchemy `Base`, a single
   `AsyncEngine`, and a single session factory (`app/database.py`). Every
   service obtains a session from the same `get_db()` and can `import` and
   query *any* of the 147 tables. There is **no database-level data
   isolation between domains today** — this is the single most important
   finding for the new platform, because Section 2's "defense-in-depth data
   isolation" principle has *no* existing substrate to build on. It must be
   built from zero.

2. **The existing AI pattern is grounded-snapshot Q&A, not NL-to-SQL.** The
   closest precedent — the **HR Copilot** (`services/hr_copilot_service.py`)
   — does *not* let the LLM write SQL. It runs hand-written, parameterised
   queries to build a compact JSON snapshot, then asks the model to answer
   *only* from that snapshot. This is a strong, safe pattern (no
   hallucinated tables, no injection surface) and a useful baseline to weigh
   against NL-to-SQL in Phase 1/2.

3. **LangGraph is already in production** (`langgraph>=0.1.0`,
   `app/aria/graph.py`, `app/ai/health_insights/graph.py`). Aria already
   implements a multi-node graph with **language detection, intent
   classification, a scope-guard, and a consent gate** — i.e. several of the
   guardrail nodes the new platform needs already exist in embryonic form.

4. **No AWS / Bedrock / `boto3` anywhere in the repo.** Production LLM
   access today is OpenAI (Aria, health insights) + Anthropic (doctor-portal
   HITL), both via direct SDKs, with a deterministic offline `DemoClient`
   fallback. Section 3's "Bedrock, ap-south-1, in-region only" requirement
   is **net-new**; the only abstraction seam that exists is
   `app/ai/__init__.py::get_llm_client()`, and it is *not* model-agnostic in
   the LangGraph sense (Aria/health-insights call `langchain_openai`
   directly).

5. **Audit logging exists but is shallow and unattributed.** `AuditMiddleware`
   writes an append-only `audit_logs` row, but **only for `/api/patients/*`**,
   **never records the query/SQL or the result**, and writes
   `user_id=None` because *nothing in the codebase sets
   `request.state.user_id`* (verified). The new platform's audit
   requirement (role + generated SQL + result hash, immutable, CERT-In
   6-hour-grade) cannot reuse this as-is.

6. **Consent enforcement is real but fails open and is narrowly scoped.**
   `ConsentMiddleware` blocks `/api/patients/{id}/*` without an active
   `medical_care` consent, but on any error it **fails open** (allows the
   request) and does not cover non-patient routes (billing, HR, lab, ops).

7. **Sensitivity is concentrated and already partly minimised.** Direct
   identifiers and health data cluster in a predictable set of tables
   (`patients`, `users`, clinical/EMR, lab, blood bank, pharmacy). Notably,
   the **HR module already minimises PII** (`aadhaar_last4`, `pan` masked on
   read, `bank_account_last4`) — good practice the analytics layer must not
   regress by re-exposing joins. **No biometric data is stored** anywhere.

8. **Cross-portal reads already happen at the code layer, legitimately.**
   Services routinely import 4–11 model modules across domains
   (`pharmacy_service` imports 11; `lab_*`, `front_desk`, `patient`,
   `aria` import 6–10). This is normal for a monolith, but it means the
   "blast radius" of a compromised/over-broad query path is *the whole
   schema*. The new platform must not widen this surface.

9. **Compliance posture is honestly documented and has known, owned gaps.**
   `docs/compliance.md` already declares gaps in **data retention,
   data classification, breach-notification workflow, and incident
   response** — all of which are *prerequisites*, not afterthoughts, for an
   analytics platform that will concentrate cross-domain data. ABDM/ABHA is
   a consent-flag stub only.

10. **Hosting, region, and secrets management are undefined in-repo.** There
    is no IaC, no Dockerfile region pin, no cloud config, no secrets-manager
    integration — only a local-dev `docker-compose.yml` and a CI workflow.
    Secrets live in `.env`. "India data residency" (Section 2) currently has
    **nothing to verify against** and is an open question for leadership.

---

## 2. Portal inventory

Source: `docs/portals.md`, `ARCHITECTURE.md`, `frontend/app/` route groups,
`backend/app/main.py` router mounts. All portals are **frontend route
groups in one Next.js app** talking to **one FastAPI backend** — they are
"independently deployable" by design intent but share one codebase and one
database today.

| Portal | Status | Frontend | Primary backend routers | Primary users |
|---|---|---|---|---|
| Public marketing + Aria chatbot | ✅ Live | `app/(public)/` | `aria`, `appointments`, `grievance`, `doctors`, `specialties`, `hospitals` | Visitors / prospective patients |
| Patient portal (+ caregiver, pharmacy & lab trackers) | ✅ Live | `app/(portal)/` | `patients`, `records`, `prescriptions`, `caregivers`, `notifications`, `sessions` | Patients, caregivers |
| Doctor portal | ✅ Live | `app/(doctor)/` | `doctor_portal`, `doctors`, `prescriptions`, `ipd_admissions` | Doctors |
| Operations / Admin / grievance / staff hub | ✅ Live | `app/(admin)/operations`, `/admin`, `/staff-portal` | `operations`, `grievance` | Hospital admin / leadership |
| Pharmacy portal (MVP B1–B4) | ✅ Live | `app/(admin)/pharmacy/` | `pharmacy` | Pharmacists, senior pharmacists |
| Front-desk portal | ✅ Live | `app/(frontdesk)/` | `front_desk` | Reception |
| Billing & Finance (+ Insurance/TPA) | ✅ Live (E1–E6) | `app/(admin)/billing/` | `billing`, `billing_config`, `billing_portal`, `billing_claims` | Cashier, billing_exec, finance |
| Lab & Pathology (L1–L3) | ✅ Live | `app/(lab)/` | `lab_portal`, `lab_reports` | Lab technicians, pathologists |
| Nurse / IPD portal (P0–P4) | ✅ Live | `app/(admin)/nurse/` | `ipd_admissions`, `nurse_portal` | Nurses |
| Employee Self-Service (ESS) | ✅ Live | `app/(employee)/` | `employee`, `performance`, `training`, `reimbursement`, `loan` | Employees |
| HR & Workforce ERP | ✅ Live (S0–S4.2 + Phase 3) | `app/(admin)/hr/` | `hr`, `payroll`, `credentialing`, `rostering`, `duty`, `locum`, `recruitment`, `onboarding`, `exit_`, `attrition`, `nabh`, `hr_copilot` | HR manager, payroll_admin, finance, admin |
| Inventory portal (non-drug, P1–P6) | ✅ Live | `app/(admin)/inventory/` | `inventory_portal` | inventory_manager, store_keeper, procurement_officer |
| Blood Bank portal (Phases 0–3b) | ✅ Live | `app/(blood-bank)/` | `blood_bank` | blood_bank_technician, blood_bank_officer |
| Super-admin · Vendor/Supplier · **Analytics/BI** · CSSD · Referral · Dietitian · OT | ⬜ Planned | — | — | — |

**Note for this initiative:** `docs/portals.md` already lists
**"Analytics / BI Dashboard — ⬜ Planned"**. This project is that line item.

**Tech stack (uniform across portals):** Next.js 14 App Router · TS ·
Tailwind · TanStack Query · Zustand (frontend); FastAPI · SQLAlchemy 2
async · Alembic · Pydantic 2 · structlog · APScheduler (backend).

**Deployment:** No production deployment manifest exists in-repo. Local dev
is `docker-compose.yml` (Postgres 16 + Redis 7 + Meilisearch + backend +
frontend). CI is `.github/workflows/ci.yml` (lint/type/test only — **no
deploy job**).

---

## 3. Schema inventory

### 3.1 How the schema is defined (and the dev/prod relationship)

- **Single source of truth:** ORM models under `backend/app/models/` (60
  model files → **147 tables**) + **61 Alembic migrations**
  (`backend/alembic/versions/`, head = `0060_widen_user_role`).
- **Dev = SQLite, Prod = Postgres, same migrations.** `app/config.py`
  defaults `DATABASE_URL` to `sqlite+aiosqlite:///./regency.db`;
  `docker-compose.yml` and CI run Postgres via
  `postgresql+asyncpg://…`. **Both run the identical Alembic migration
  chain** (`alembic upgrade head`), and `app/models/CLAUDE.md` +
  `app/database.py` enforce *portable types only* (`sa.Uuid`, `sa.JSON`,
  `sa.String`, `sa.Float`) with **no `sqlalchemy.dialects.postgresql`
  imports**.
- **Divergence assessment:** By construction there is **no intended schema
  divergence** between dev SQLite and prod Postgres — same models, same
  migrations, portable types, enforced by review + CI (CI's backend job runs
  the suite against Postgres). The known *behavioural* divergence is
  operational, not structural: SQLite has **no per-connection GRANTs / no
  native row-level security**, which is exactly why Section 6's data
  isolation must be a portable app-layer abstraction (Section 2's
  requirement), with Postgres RLS as a redundant prod-only layer.
- **Row counts:** The dev SQLite file is **not committed** (gitignored); row
  counts are entirely seed-dependent (`backend/seed.py`,
  `seed_blood_bank.py`, `seed_inventory.py`, `seed_lab.py`,
  `seed_pharmacy.py`, `scripts/seed_shivani_demo.py`). No production data is
  present in the repo, so **no real row counts are reported** here (this also
  satisfies the "never print real PHI" constraint).

### 3.2 Tables grouped by domain (147 total)

Grouped to mirror portal ownership. "Shared core" tables are read by many
portals; everything else is functionally owned by one portal but is
*technically* reachable by all (see Section 6).

**Shared identity / consent / audit (cross-cutting core)**
`users`, `patients`, `doctors`, `hospitals`, `specialties`,
`caregiver_profiles`, `caregiver_relationships`, `dependent_linked_devices`,
`caregiver_audit_log`, `consents`, `audit_logs`, `notifications`

**Clinical / EMR (Doctor + Patient portals)**
`encounters`, `appointments`, `slots`, `opd_session`, `doctor_availability`,
`availability_override`, `doctor_analytics`, `department_loads`,
`soap_notes`, `consultation_notes`, `diagnoses`, `health_records`,
`reports`, `records`, `vitals`, `medications`, `ai_alerts`

**Prescriptions / Pharmacy**
`prescriptions`, `prescription_items`, `prescription_fulfillments`,
`prescription_substitutions`, `refill_requests`, `drug_master`,
`drug_interactions`, `pharmacy_counters`, `pharmacy_tokens`

**IPD / Nursing**
`admissions`, `beds`, `wards`, `nursing_tasks`,
`medication_administrations`, `care_plan_items`, `intake_output_events`,
`clinical_escalations`, `shift_handovers`

**Lab / Pathology**
`lab_orders`, `lab_order_items`, `lab_specimens`, `lab_worklists`,
`lab_reports`, `lab_report_summaries`, `lab_result_items`,
`analyzer_results`, `qc_materials`, `qc_runs`, `reagent_lots`,
`histopath_cases`, `test_catalog`, `test_panel_items`

**Blood Bank**
`blood_donors`, `blood_donations`, `blood_donation_screenings`,
`blood_units`, `blood_requests`, `blood_crossmatches`, `blood_transfusions`,
`transfusion_reactions`, `blood_camps`

**Billing & Finance / Insurance**
`billing_accounts`, `invoices`, `invoice_line_items`, `charges`, `payments`,
`packages`, `package_items`, `tariffs`, `tariff_rates`, `rate_plans`,
`payers`, `insurance_claims`, `claim_events`, `purchase_requests`

**HR & Workforce (HR ERP + ESS)**
`employees`, `employee_documents`, `employee_licenses`, `employee_loans`,
`loan_repayments`, `designations`, `departments`, `attendance_records`,
`leave_requests`, `leave_balances`, `leave_types`, `payroll_runs`,
`payslips`, `salary_components`, `salary_structures`, `payroll_anomalies`,
`statutory_configs`, `credentialing_records`, `clinical_privileges`,
`privilege_grants`, `cme_records`, `shifts`, `shift_assignments`,
`staffing_requirements`, `on_call_assignments`, `locum_engagements`,
`locum_sessions`, `onboarding_cases`, `onboarding_tasks`, `exit_cases`,
`exit_clearance_items`, `candidates`, `job_requisitions`,
`reimbursement_claims`, `reimbursement_items`, `appraisals`,
`appraisal_cycles`, `appraisal_goals`, `training_courses`,
`training_records`, `training_sessions`, `attrition_risks`

**Inventory (non-drug supply chain)**
`inventory_items`, `inventory_stores`, `inventory_batches`,
`inventory_supply_batches`, `inventory_vendors`, `inventory_goods_receipts`,
`inventory_goods_receipt_lines`, `inventory_indents`,
`inventory_indent_lines`, `inventory_stock_counts`,
`inventory_stock_count_lines`, `inventory_purchase_requisitions`,
`inventory_purchase_requisition_lines`, `inventory_purchase_orders`,
`inventory_purchase_order_lines`, `inventory_vendor_returns`,
`inventory_vendor_return_lines`, `inventory_recall_notices`,
`inventory_cold_chain_excursions`, `inventory_demand_forecasts`

**Operations / Admin**
`operations_metrics`, `grievance_tickets`

> An exhaustive column-level catalogue already exists at
> `docs/database_schema.md`; this section deliberately stays at table
> granularity to avoid duplicating it and to keep the audit scannable. The
> classification below drills into the columns that *drive* sensitivity.

### 3.3 Key relationship anchors

- `users` 1:1 `patients` (`patients.user_id` → `users.id`, **nullable** to
  support caregiver-managed dependents).
- `users` 1:1 `doctors`. `employees.doctor_id` optionally links HR identity
  to clinical identity (relevant: an HR query *can* be joined to clinical
  identity).
- Nearly every clinical/financial/lab table carries a `patient_id` FK →
  `patients.id`, which is the join key that makes cross-domain correlation
  (and cross-domain leakage) trivially possible in a shared DB.

---

## 4. Sensitivity classification

Categories per the Phase 0 brief: **DI** = direct identifier (name, phone,
email, MRN/UUID, Aadhaar/ABHA); **H** = health/clinical;
**F** = financial; **B** = biometric; **O** = demographic / non-sensitive
operational. Under DPDP Act 2023 all of DI/H/F are *personal data*; health
data additionally carries ABDM HDM-policy obligations. **No biometric (B)
data is stored anywhere in the schema** (Aadhaar is stored as `last4` only —
not biometric).

"Portals that access today" reflects the *intended* owner(s); recall from
Section 6 that **all backends can technically read every table**.

| Table.column (representative) | Category | Portals that access today |
|---|---|---|
| `users.mobile`, `users.email`, `users.password_hash` | DI (+ credential) | Auth (all portals via login) |
| `patients.full_name`, `.date_of_birth`, `.gender` | DI / O | Patient, Doctor, Front-desk, Nurse, Billing, Lab |
| `patients.abha_id` | DI (national health ID) | Patient (stub; ABDM not live) |
| `patients.address_line1/2`, `.city`, `.pincode`, `.district`, `.state` | DI / O (demographic) | Patient, Front-desk, Ops analytics |
| `patients.blood_group`, `.conditions`, `.allergies`, `.patient_flags` | H | Patient, Doctor, Pharmacy, Nurse |
| `patients.ai_health_score`, `.ai_summary` | H (AI-derived) | Patient, Doctor |
| `patients.emergency_contact` (JSON name/relation/phone) | DI | Patient, Front-desk |
| `vitals.*` (BP, sugar, SpO₂, HR, temp, weight) | H | Doctor, Nurse, Patient |
| `encounters.*`, `soap_notes.*`, `consultation_notes.*`, `diagnoses.*` | H | Doctor, Nurse |
| `health_records.*`, `reports.*`, `records.*` | H | Patient, Doctor |
| `medications.*`, `prescriptions.*`, `prescription_items.*` | H | Doctor, Pharmacy, Patient |
| `lab_orders.*`, `lab_reports.*`, `lab_result_items.*`, `histopath_cases.*` | H | Lab, Doctor, Patient |
| `admissions.*`, `medication_administrations.*`, `care_plan_items.*`, `intake_output_events.*` | H | Nurse, Doctor |
| `blood_donors.*`, `blood_donation_screenings.*` (incl. TTI results), `blood_transfusions.*`, `transfusion_reactions.*` | H | Blood Bank, Doctor |
| `billing_accounts.*`, `invoices.*`, `charges.*`, `payments.*` | F (+ patient link) | Billing, Front-desk, Finance |
| `insurance_claims.*`, `claim_events.*`, `payers.*` | F | Billing, Finance |
| `employees.pan` (masked on read), `.aadhaar_last4`, `.bank_account_last4`, `.bank_ifsc`, `.uan`, `.esic_number` | DI / F | HR, Payroll, Finance |
| `payslips.*`, `salary_structures.*`, `salary_components.*`, `payroll_runs.*` | F | Payroll, Finance, HR |
| `employee_licenses.*`, `credentialing_records.*`, `clinical_privileges.*`, `cme_records.*` | DI / O | HR, Credentialing |
| `attendance_records.*`, `leave_requests.*`, `shift_assignments.*`, `appraisals.*`, `attrition_risks.*` | O / DI | HR, ESS |
| `grievance_tickets.*` | DI / H (may contain free-text complaint) | Admin, Doctor |
| `inventory_*` (items, vendors, POs, batches, forecasts) | O / F (vendor + cost) | Inventory, Procurement |
| `drug_master.*`, `drug_interactions.*`, `test_catalog.*`, `tariffs.*`, `specialties.*`, `hospitals.*`, `departments.*` | O (reference data) | Many |
| `operations_metrics.*`, `doctor_analytics.*`, `department_loads.*` | O (aggregate) | Ops/Admin |
| `audit_logs.*`, `caregiver_audit_log.*`, `consents.*` | DI (meta/consent) | Compliance/admin |

**Reading for the analytics platform.** A natural-language leadership
question like *"compare Q1 vs Q2 revenue across branches and correlate with
staffing"* touches **F (billing) + O (HR rostering) + O (ops)** and is
defensible to aggregate. The danger is that the *same join key*
(`patient_id`, `employee_id`) makes it trivial to drift from aggregate (O/F)
into individual-level **H/DI**. The output filter and per-domain isolation
(Section 2) exist precisely to stop that drift.

---

## 5. Identity & access model summary

**Authentication.** Stateless **JWT, HS256**, single shared `JWT_SECRET`
(`app/dependencies.py`, `app/config.py`). Patients authenticate via mobile
OTP; staff via username/password (`password_hash`, bcrypt). Token payload:
`{ sub, role, patient_id?, doctor_id? }`. There is **no SSO / IdP** and **no
session store** — the JWT is the whole identity. A startup validator rejects
a `JWT_SECRET` shorter than 32 chars.

**Authorisation (RBAC).** A single `UserRole` enum (`app/models/user.py`,
stored as VARCHAR via `native_enum=False`) with **~25 roles**: `patient`,
`doctor`, `admin`, `nurse`, `pharmacist`, `senior_pharmacist`,
`inventory_manager`, `store_keeper`, `procurement_officer`, `front_desk`,
`cashier`, `billing_exec`, `finance`, `lab_technician`, `pathologist`,
`employee`, `hr_manager`, `payroll_admin`, `blood_bank_technician`,
`blood_bank_officer`. Enforcement is via FastAPI dependency guards in
`app/dependencies.py` (`get_current_doctor`, `get_current_billing_staff`,
`get_current_hr`, `get_current_inventory_staff`, …) — i.e. **role checks at
the route boundary**, not at the data/row boundary.

**Caregiver "acting-for".** `X-Acting-For: <patient_uuid>` header is
validated server-side against an *active* caregiver relationship
(`get_active_patient_id`) before dependent data is returned — a genuine
row-scoped authorisation, but specific to the patient/caregiver subsystem.

**Notable characteristics relevant to the new platform:**
- `admin` is broad: `get_current_admin` admits **both `admin` and
  `doctor`**, and `admin` appears in nearly every role allow-list — so an
  `admin` token is, in practice, a near-universal key at the API layer.
- Several MVP surfaces (pharmacy queue/dispense) deliberately use
  `get_optional_user` and **defer RBAC to the frontend `<AdminGuard>`** —
  meaning the *backend* does not always enforce the role. The frontend guard
  is not a security boundary for a programmatic analytics caller.
- There is **no attribute-based access control (ABAC)** and **no
  branch/hospital-scoped data filtering at the identity layer** (some
  services accept an optional `hospital_id` *parameter*, but it is not
  derived from the token as a hard tenancy boundary).

**No existing cross-portal *shared identity service*** beyond "the same
`users` table + the same JWT secret." Every portal trusts the same token.

---

## 6. Cross-portal data exposure findings (pre-AI baseline)

This is the leakage surface the new system must not worsen — mapped
honestly.

**Finding F-1 (structural, high): one DB credential for the whole schema.**
`app/database.py` creates exactly one engine from one `DATABASE_URL` and one
`AsyncSessionLocal`. There are **no per-domain DB roles, no per-connection
GRANTs, no schemas/search_path separation, and no row-level security** in
dev or prod. Any code holding a `get_db()` session has unrestricted
read/write to all 147 tables. *Impact:* Section 2's "a jailbroken agent
should be structurally incapable of reaching data outside its scope" has no
existing enforcement substrate — it is greenfield.

**Finding F-2 (code-layer, expected for a monolith): pervasive cross-domain
model imports.** Services routinely import many domains' models:
`pharmacy_service` (11 model modules), `lab_result_service`/`lab_order_service`
(10), `front_desk_service` (9), `patient_service`/`opd_booking_service`/
`doctor_service` (8), `aria_service`/`nabh_evidence_service` (6). This is
*legitimate* business logic, but it confirms there is no module-level data
boundary — the import graph already spans domains, so a new agent added to
this process inherits the same unrestricted reach unless explicitly
sandboxed.

**Finding F-3 (precedent worth copying): HR Copilot proves a safe pattern.**
`hr_copilot_service.py` is read-only, **never lets the LLM emit SQL**, runs
fixed parameterised queries, hands the model a bounded JSON snapshot, caps
how many names it surfaces (`_MAX_NAMES = 8`), and instructs "answer ONLY
from HR_CONTEXT … never invent." It is *scoped to HR models only*. This is
the cleanest existing answer to "no hallucination" + "domain scoping," but
its scoping is by *convention* (which models the author imported), **not by
credential** — so it does not satisfy F-1.

**Finding F-4 (auth): `admin` is a near-universal key; some backends defer
RBAC to the UI.** Combined with F-1, an `admin`-scoped analytics caller
could read essentially everything. The pharmacy `get_optional_user` pattern
means a programmatic caller can reach some endpoints without a role at all.

**Finding F-5 (audit): no query-level audit and no actor attribution.**
`AuditMiddleware` covers only `/api/patients/*`, logs neither query text nor
results, and writes `user_id=None` (nothing sets `request.state.user_id`).
There is **no place today that logs "who asked what question / what SQL ran
/ what came back."** The new platform must add this; it cannot extend the
current middleware.

**Finding F-6 (consent): fail-open + narrow scope.** `ConsentMiddleware`
only guards `/api/patients/{id}/*` and **fails open on any error**. Analytics
queries that read patient-derived data via *other* routes/domains are not
consent-gated at all today.

> None of F-1…F-6 were modified. They are recorded so Phase 2 can design the
> isolation/audit/consent substrate deliberately rather than assume one
> exists.

---

## 7. Infrastructure summary

**Cloud / region / residency.** *Undefined in-repo.* There is **no IaC, no
Terraform/CloudFormation, no Kubernetes manifest, no cloud-provider config,
no region pin, and no `boto3`/AWS/GCP/Azure reference** anywhere in the
codebase (verified by search). The only orchestration artifact is
`docker-compose.yml`, which is explicitly local-dev. **Section 2's "India
data residency" therefore has nothing to verify against today** — it is an
open question for leadership (see Section 9).

**Datastores.** Postgres 16 (prod intent) / SQLite (dev default); Redis 7
(optional — in-memory fallback in `app/redis_client.py`); Meilisearch v1.7
(search). Connection pool configured for Postgres (`pool_size=10`,
`max_overflow=20`, `pool_pre_ping=True`); SQLite uses
`check_same_thread=False`.

**AI providers.** OpenAI (`OPENAI_API_KEY`, `gpt-5-nano-mini`) for Aria + health
insights via `langchain-openai`/`langgraph`; Anthropic
(`ANTHROPIC_API_KEY`) for doctor-portal HITL via `app/ai/anthropic_client.py`.
Both fall back to a deterministic `DemoClient` when keys are absent. The
**only model-selection seam** is `app/ai/__init__.py::get_llm_client()`, and
it covers the Anthropic/Demo path only — the LangGraph/OpenAI paths import
`langchain_openai` directly, so there is **no single model-agnostic config
layer** as Section 3 requires. **No Bedrock, no in-region routing, no
provider allowlist** exists.

**Secrets management.** Environment variables loaded from `.env` via
`pydantic-settings` (`app/config.py`). No vault / KMS / SSM Parameter Store
integration. `.env.example` ships **dev placeholders only** (no real
secrets, confirmed). `docker-compose.yml` contains a hardcoded **dev**
Postgres password (`regency_dev`) — acceptable for local, must not reach
prod.

**Observability / logging.** `structlog` (JSON in non-dev, pretty in dev) +
`RequestIDMiddleware` (`X-Request-ID`) correlation. **No tracing / metrics
backend, and no Langfuse or equivalent LLM-eval tracer** is present —
Section 3's self-hosted Langfuse is net-new.

**Query-level audit logging today:** **none** (see F-5). Application-level
audit exists only for `/api/patients/*` mutations and does not capture
queries or results.

**CI/CD.** `.github/workflows/ci.yml` runs docs drift-check, backend
lint/type/test (against a Postgres service container + SQLite unit runs),
and frontend lint/typecheck/test. **No deployment pipeline** is defined.

---

## 8. Compliance gap flags

Cross-referenced against **DPDP Act 2023 / DPDP Rules 2025**, **ABDM Health
Data Management Policy**, and **CERT-In 2022 Directions**. Items marked
*pre-existing* are already gaps today, independent of the new AI platform
(several are already acknowledged in `docs/compliance.md` §7); items marked
*new-platform* become material specifically because this initiative
concentrates cross-domain data.

| # | Gap | Standard(s) | Pre-existing? | Why it matters for analytics |
|---|---|---|---|---|
| C-1 | **No data-isolation substrate** (one DB credential, no RLS, no per-domain roles) — F-1 | DPDP §8 (security safeguards) | Pre-existing | Defeats Section 2's defense-in-depth requirement at the root; must be built before any agent touches real data |
| C-2 | **No query/answer audit, no actor attribution** (F-5) | DPDP §8(6) breach record-keeping; CERT-In 6-hour reporting; IT Act accountability | Pre-existing | Cannot reconstruct "who asked what, what SQL ran, what was returned" — the exact record CERT-In/DPDP need |
| C-3 | **Audit log has no tamper-evidence** (append-only by convention, no hash chain / WORM) | DPDP §8(6); CERT-In log-integrity expectations | Pre-existing (`compliance.md` §3) | Analytics concentrates sensitive reads; logs become a prime tampering target |
| C-4 | **No data-residency guarantee / region undefined** (Section 7) | DPDP (cross-border transfer rules); ABDM HDM (in-country storage) | Pre-existing | Real-data inference must be in-region (Section 2); nothing enforces or even documents region today |
| C-5 | **No data-retention / purge policy or job** | DPDP §8(7) storage-limitation; DPDP Rules 2025 | Pre-existing (`compliance.md` §7.1) | Cached analytics results, traces, and snapshots will accumulate sensitive data with no expiry |
| C-6 | **No formal data-classification scheme encoded** | DPDP; ABDM HDM | Pre-existing (`compliance.md` §7.2) | This document is a first pass; the platform needs classification as *code* (which columns an agent may aggregate vs. never surface) |
| C-7 | **No breach-notification / incident-response workflow** | DPDP §8(6); CERT-In 2022 (6-hour incident reporting) | Pre-existing (`compliance.md` §7.3) | A leak via the analytics layer would have no runbook |
| C-8 | **Consent enforcement fails open & is narrow** (F-6) | DPDP §6 (consent), §7 (purpose limitation); ABDM consent artefacts | Pre-existing | Analytics over patient-derived data needs purpose-bound consent that does not silently degrade to "allow" |
| C-9 | **ABDM/ABHA is a stub** (`consent_abdm_sharing` flag only) | ABDM HDM Policy | Pre-existing (`compliance.md` §6) | If analytics ever touches ABHA-linked data, the consent-artefact + gateway obligations are unmet |
| C-10 | **No PII/PHI redaction layer** (masking is review-convention) | DPDP §8 data-minimisation; ABDM | Pre-existing (`compliance.md` §5) | Section 2's "output filter (redact/aggregate by role)" has no existing primitive to build on |
| C-11 | **No provider allowlist / region routing for LLM calls; no zero-retention posture** | DPDP cross-border; ABDM | New-platform | Real-data requests could be sent to a non-allowlisted, out-of-region model; Section 3 requires fail-closed |
| C-12 | **Self-hosted eval/trace store (Langfuse) absent** | DPDP §8 (traces may carry sensitive content) | New-platform | Traces of analytics queries will contain sensitive-derived content and must not go to third-party SaaS |
| C-13 | **`admin` is a near-universal role; some backends defer RBAC to UI** (F-4) | DPDP §7 purpose limitation; least privilege | Pre-existing | An analytics caller inheriting `admin` would bypass intended domain scoping |

> Per Phase 0 constraints, each gap above is **flagged, not fixed.**

---

## 9. Open questions for you

1. **Cloud & region.** There is no cloud/region/IaC in the repo. Is prod
   already running somewhere (and if so, where/which region), or is hosting
   genuinely greenfield? Section 3 says "AWS preferred — confirm against what
   Phase 0 finds," and Phase 0 finds **nothing committed** — so this needs a
   leadership answer before residency (C-4) can be designed.

2. **Tenancy / branch scoping.** Should analytics answers be scoped by
   hospital/branch (Kanpur / Lucknow / Gorakhpur) as a hard boundary derived
   from identity, or is leadership expected to query across all branches?
   Today branch (`hospital_id`) is an optional *parameter*, not a token-level
   tenancy boundary.

3. **Who are the platform's users, exactly, and with what role?** Should the
   analytics chat run under a *new dedicated least-privilege identity per
   domain* (recommended given F-1/F-4), or reuse existing staff roles? "Reuse
   `admin`" would inherit near-universal reach.

4. **Aggregate-only vs. row-level.** For leadership analytics, is the
   intended answer surface **aggregate metrics only** (counts, sums, rates),
   or are drill-downs to individual patients/employees ever in scope? This
   determines how aggressive the output filter (C-10) must be.

5. **Consent basis for secondary use.** Analytics is arguably a *secondary
   purpose* relative to the consent captured at registration
   (`medical_care`, `consent_data_processing`). Do we treat
   leadership analytics as covered "legitimate use," require de-identified
   data only, or capture a new purpose? (DPDP §7 purpose limitation.)

6. **Real vs. synthetic data for the pilot.** Section 3 allows the existing
   OpenAI key for *synthetic/seeded* dev data only. Confirm the pilot starts
   against seed data (so no residency/Bedrock dependency blocks Phase 2
   prototyping), with the Bedrock/in-region path gated before any real-data
   cutover.

7. **Reuse vs. rebuild the audit trail.** Given F-5/C-2/C-3, do you want the
   new query-audit table to be a *separate* immutable store (recommended), or
   an extension of `audit_logs`? (Phase 2 will propose; flagging the decision
   now.)

8. **Scope of "every portal."** `docs/portals.md` lists planned portals
   (Super-admin, Vendor, CSSD, Referral, Dietitian, OT). Should the analytics
   architecture reserve domain-agent slots for the *planned* portals now, or
   only the live ones?

---

*End of Phase 0 deliverable. Per the project instructions, I am stopping
here and awaiting human review before beginning Phase 1 (platform &
architecture research). No implementation, dependency, or schema change has
been made.*

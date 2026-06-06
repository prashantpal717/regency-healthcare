# Employee Management / HR & Workforce ERP — Analysis & Design

> Status: **Proposal / design** (no code yet). This doc is the Phase-1→3
> blueprint the Employee/HR ERP portal will be built against, in the style
> of [`lab-pathology-portal-design.md`](./lab-pathology-portal-design.md),
> [`billing-payments-portal-design.md`](./billing-payments-portal-design.md)
> and [`dual-mode-scheduling-design.md`](./dual-mode-scheduling-design.md).
>
> Author pass: 2026-06-06. Stakeholder-locked decisions are in §11.
> Backed by (a) a full audit of the existing monorepo and (b) a cited
> market analysis of best-in-class HRMS/HCM platforms and Indian
> statutory + NABH requirements (sources in §13).

---

## 0. Executive summary

Regency runs three hospitals (Kanpur · Lucknow · Gorakhpur) but has **no
native system for the people who run them**. Staff exist only as `User`
rows with a non-patient role; there is no employee master, no attendance,
no leave, no payroll, no rostering, and no credential tracking. This
document specifies an **Employee Management / HR & Workforce ERP** that
closes that gap.

The reference platform Regency uses today (an HRMThread-style HRMS) is a
competent **generic** payroll+HR suite. The market analysis is blunt about
the opportunity: **no Indian product today bundles NABH credentialing +
Indian statutory payroll + 24×7 clinical rostering in one system.** Generic
HRMS leaders (greytHR, Keka, Darwinbox) nail payroll/compliance; clinical
tools (rostering, credentialing) are mostly US/UK and do not map to
NMC / State Medical & Nursing Councils. So this build is deliberately
**two-layered**:

- **Table-stakes layer** — match the India HRMS leaders on the irreducible
  core: employee master, attendance, leave, payroll + statutory, ESS.
  Miss this and we are not credible.
- **Healthcare moat layer** — credentialing & privileging, license/
  registration-renewal tracking, clinical duty rosters with skill-mix
  safety, on-call/locum, CME, NABH HRM evidence. **This is the
  differentiation** — what makes it *Regency's* ERP, not a rebadged HRMS.

**Key decision: we build, not buy — and we extend, not reinvent.** ~70% of
the cross-cutting plumbing a commercial HRMS sells as premium already
exists and is battle-tested elsewhere in this monorepo: append-only audit
(`audit_logs` + middleware), DPDP consent plumbing, JWT auth + role guards,
bilingual i18n with enforced parity, a notification engine (in-app + SMS),
an APScheduler job runner, and a clean router→service→model→schema pattern
behind a 70% coverage gate. The HR portal *slots into* this — one ledger,
one consent model, one audit trail.

**Three phases (each independently shippable):**

- **Phase 1 (MVP)** — employee master + attendance + leave + **full
  Indian statutory payroll** + ESS, plus three healthcare-moat teasers
  (license-expiry tracker, NABH personal file + staff health, read-only
  24×7 roster preview).
- **Phase 2** — attendance v2 (geo/face/biometric/WhatsApp), recruitment +
  onboarding, performance/OKR, training, reimbursements, loans, exit/FnF,
  analytics + first AI assists.
- **Phase 3 (the moat)** — credentialing & privileging, clinical rostering
  with skill-mix safety, on-call/locum, CME, full NABH HRM evidence pack,
  HR copilot.

---

## 1. Why this is not "just another HRMS"

The reference HRMS catalogue Regency shared covers the generic surface
well: employee database, payroll, attendance, leave, recruitment, PMS,
training, travel, loans, reimbursements, ESS, mobile, onboarding, payroll
outsourcing. We will match all of it across the phases. But three facts
from the market analysis reshape the strategy:

1. **The Indian statutory engine is table-stakes, not premium.** greytHR,
   Keka and RazorpayX all treat PF/ESIC/PT/TDS as core. An Indian product
   that cannot file is not a product.
2. **The global leaders set the UX/analytics bar** (Workday, Rippling): a
   single employee data model, self-service everything, real-time
   workforce/cost/compliance dashboards.
3. **The healthcare workforce gap is genuinely unmet.** NABH HRM (Chapter
   on Human Resource Management, 6th ed., Jan 2025) mandates a documented
   employee personal file, training-on-JD records, staff health/occupational-
   hazard management (HRM.9), and **separate credentialing & privileging**
   standards for doctors / nursing / para-clinical staff — verified,
   documented, periodically updated, with privileges granted in line with
   qualification & registration. No Indian HRMS bundles this with payroll
   and 24×7 rostering. **That gap is Regency's moat.**

---

## 2. What we reuse vs. build new (grounded in the codebase)

The single biggest advantage: this is **not** a greenfield build.

| Capability | Already exists — reuse | What we add |
|---|---|---|
| **Identity & login** | `User` model + `UserRole` enum (already has nurse, pharmacist, front_desk, cashier, finance…), JWT (HS256, 24h access / 30d refresh), `dependencies.py` DI hierarchy | Roles `hr_manager`, `payroll_admin`, `employee`; seeded staff accounts (real SSO → Phase 2) |
| **Access control** | `AdminGuard allow={[...]}` per-page guard pattern | `EmployeeGuard`, `HRGuard`, `PayrollGuard`; new `(employee)` route group via `/new-portal` |
| **Audit / DPDP** | `audit_logs` + `AuditMiddleware` (append-only, best-effort, request-id correlated); `consents` + `ConsentMiddleware` | HR actions (hire, salary change, leave approval, credential edit); employee-data consent purpose |
| **"Act on behalf of"** | Caregiver `X-Acting-For` header pattern | Manager-acting-for-report (roster edits, approvals) |
| **Notifications** | Bilingual in-app + SMS, `NotificationEventType` enum, read-tracking | HR events (shift assigned, leave approved, payslip ready, license expiring); WhatsApp channel (Phase 2) |
| **Background jobs** | APScheduler in lifespan (`metrics_jitter`, `opd_materialiser`, `queue_keepalive`) | `leave_accrual`, `roster_finaliser`, `payroll_run`, `license_expiry_scanner` |
| **i18n** | `frontend/lib/i18n/en.ts` ↔ `hi.ts` parity enforced by TS | `t.employee.*` + `t.hr.*` namespaces |
| **DB / migrations** | Alembic (head **0027**), portable SQLAlchemy 2 types (`sa.Uuid`, `sa.JSON`…), async sessions | New migrations **0028+** for HR tables |
| **Org structure** | `Hospital` (= the 3 branches), `Specialty`, `Doctor` (carries `registration_number`, `qualification`, `experience_years`) | `Department`, `Designation/Grade`, `Employee` master; seed clinical employees from existing `Doctor` rows |
| **Canonical pattern** | router (transport) → service (logic) → model → schema → test, 70% gate; `ValueError`→400 / `PermissionError`→403 / `LookupError`→404 | Same pattern for every HR endpoint |

**Net:** the cross-cutting "hard parts" (audit, consent, auth, i18n, jobs,
notifications) are done. New work concentrates in HR-domain models +
screens + the Indian statutory engine.

---

## 3. Personas & sub-surfaces

| Persona | Surface | Primary needs |
|---|---|---|
| **Employee** (clinical + non-clinical) | `(employee)` portal + mobile-first ESS | Profile, attendance/punch, leave, payslip, documents, my-roster, my-licenses, tax declaration |
| **Manager / HOD** | `(employee)` with manager role | Approvals (leave, regularization), team roster, team directory |
| **HR Manager** | `(admin)` HR pages | Employee lifecycle (onboard→exit), policy config, directory, credentialing review |
| **Payroll Admin** | `(admin)` payroll pages | Salary structures, payroll runs, statutory outputs, payslip release |
| **Super-admin** | `(superadmin)` (already planned) | Org/branch/role config, compliance dashboards |

---

## 4. Full module catalogue → phase mapping

Legend: 🟢 MVP (Phase 1) · 🟡 Phase 2 · 🔵 Phase 3 (healthcare moat)

| Module | Capability | Phase |
|---|---|---|
| **Employee Master / Core HR** | Profile, personal/professional info, qualifications, documents, emergency contacts, org hierarchy, branch/department/designation, movement/transfer history | 🟢 |
| | Statutory IDs (UAN/PF, ESIC, PAN, Aadhaar — DPDP-encrypted), nominations (PF/gratuity/LIC) | 🟢 |
| **Attendance** | Manual/CSV-import punch, shift assignment, regularization, late/OT/comp-off, registers | 🟢 |
| | Mobile geo-fenced + selfie/face attendance, real-time biometric device integration | 🟡 |
| **Leave** | Types (CL/PL/SL/comp/custom), accrual, balances, apply→approve workflow, ledger, encashment, carry-forward | 🟢 |
| **Payroll** | Salary structures (earning/deduction heads, formula engine), monthly run, payslips, register, hold/freeze | 🟢 |
| | **India statutory:** PF (ECR), ESIC, PT (state-configurable), LWF, TDS/24Q, Form 16, gratuity, bonus | 🟢 *(see §6 risk)* |
| | Full & Final settlement, supplementary/arrears, bank transfer files, JV export (Tally) | 🟢 (bank+JV) / 🟡 (FnF) |
| **ESS** | Payslip, leave apply, attendance view, profile self-update (HITL), tax declaration | 🟢 |
| **Reimbursements & Claims** | Medical/LTA/custom, limits, claim→approval, reimbursement payslip | 🟡 |
| **Loans & Advances** | Loan types, disbursement, EMI recovery, ledger, online application | 🟡 |
| **Recruitment / ATS** | Requisition→vacancy→approval, resume DB + parsing, shortlist, interview scheduling, offer/appointment letters | 🟡 |
| **Onboarding** | Pre-join data collection, document upload, verification workflow, dashboard | 🟡 |
| **Performance (PMS)** | KRA/goals, appraisal cycles, 360°, OKR/continuous, increment/promotion recommendations | 🟡 |
| **Training / L&D** | Catalog, calendar, nominations, faculty/venue, capacity | 🟡 |
| **Travel** | Requests, bookings, multi-level approvals, travel desk | 🔵 |
| **Timesheet** | Hourly/daily/weekly, project/activity, CTC allocation | 🔵 |
| **Exit** | Online resignation, clearance workflow, auto-FnF trigger | 🟡 |
| **MOAT — Credentialing & Privileging** | Doctors / nursing / para-clinical: verify qualification+registration+training, grant scoped privileges, periodic re-verify (HITL) — *NABH HRM* | 🔵 |
| **MOAT — License/Registration renewal** | NMC / State Medical Council / Nursing Council expiry + configurable alerts | 🟢 *(lite)* → 🔵 *(full)* |
| **MOAT — Clinical Duty Roster** | 24×7 nurse/doctor rostering, fixed+rotating patterns, **skill-mix safety** (flag unsafe/understaffed shifts), swaps | 🟢 *(read-only preview)* → 🔵 *(full)* |
| **MOAT — On-call / Emergency duty** | On-call rotation distinct from shifts, emergency allocation | 🔵 |
| **MOAT — Locum / Contract clinician** | Onboard, credential-check, assign, pay temporary clinical staff | 🔵 |
| **MOAT — CME / CPD tracking** | Credit capture tied to license-renewal eligibility | 🔵 |
| **MOAT — NABH HRM evidence** | Employee personal file, training-on-JD, staff health/immunization (HRM.9), appraisal evidence | 🟢 *(file+health)* → 🔵 *(full)* |
| **Analytics** | Headcount, attrition, cost, compliance, productivity dashboards; AI attrition prediction, HR copilot, payroll anomaly detection (all HITL + audited) | 🟡 / 🔵 |
| **Integrations** | Biometric devices, Tally JV, bank files, EPFO/ESIC portals, WhatsApp payslip delivery | 🟢 (bank+JV) / 🟡 (rest) |

---

## 5. 🟢 Phase 1 — MVP (the demo presented to Regency)

**Goal:** a coherent, clickable, *real-data* slice that proves (a) we match
HRMS table-stakes including full Indian statutory and (b) we already speak
"hospital."

### 5.1 MVP modules

| # | Module | MVP scope |
|---|---|---|
| 1 | **Employee Master / NABH personal file** | Profile, professional/personal info, qualifications, org hierarchy, branch+dept+designation, **statutory IDs (UAN/ESIC/PAN/Aadhaar/bank — encrypted)**, nominations, documents, **staff health & immunization (NABH HRM.9)**, movement history |
| 2 | **Attendance** | Shift assignment, web + manual punch, **CSV biometric import** (so the live demo runs on real data), regularization→approval, monthly register |
| 3 | **Leave** | Configurable types, accrual job, apply→approve→ledger, balances, carry-forward/encashment config |
| 4 | **Payroll + full statutory** | Salary structures, formula engine, monthly run consuming attendance/leave, **bilingual payslip PDF**, salary register, **PF ECR · ESIC · PT (state) · LWF · TDS/24Q · Form 16 · gratuity accrual**, bank transfer file, Tally JV export |
| 5 | **ESS (employee + manager)** | Dashboard, self-profile (HITL approve), attendance, leave apply, payslips, tax declaration, documents, **my-licenses with expiry countdown** |
| 6 | **License/registration tracker** | Per-clinical-employee NMC/council expiry + daily `license_expiry_scanner` alert job |
| 7 | **Roster preview (read-only)** | 24×7 ward shift-grid view (no editing) — teases Phase-3 clinical rostering |

### 5.2 MVP cross-cutting (non-negotiable, mostly reuse)

- Every mutation → `audit_logs`. Employee PII (Aadhaar/PAN/bank) encrypted
  at rest; access gated + audited (DPDP Act 2023 / IT Act 2000).
- Full **en/hi parity** for all new strings.
- Role guards: `EmployeeGuard`, `HRGuard`, `PayrollGuard`.
- **Seeded staff accounts** for the demo (HR / manager / employee logins);
  real staff SSO is a Phase-2 hardening task.
- Any AI touchpoint passes the **HITL accept/reject gate** (root rule #2).

### 5.3 MVP data model (new tables, ≈ 0028–0036)

`employees` · `departments` · `designations` (grade/band) · `shifts` ·
`shift_assignments` · `attendance_records` · `leave_types` ·
`leave_balances` · `leave_requests` · `salary_structures` +
`salary_components` · `payroll_runs` + `payslips` ·
`statutory_config` (effective-dated PF/ESIC/PT/LWF/TDS rates & slabs) ·
`employee_documents` · `employee_licenses`.

All portable SQLAlchemy 2 types only (no `sqlalchemy.dialects.postgresql.*`).
Money in **integer paise** (consistent with the billing programme).

### 5.4 MVP demo storyboard

1. HR onboards a nurse → assigns Lucknow branch, ICU department, rotating
   shift, captures registration + encrypted statutory IDs.
2. Nurse logs into ESS (mobile view) → sees roster, punches attendance,
   applies for leave.
3. Manager approves leave → balance updates live.
4. Payroll admin runs March payroll → attendance/leave flow in → statutory
   line items (PF/ESIC/PT/TDS) compute → **bilingual payslip** generated →
   released to ESS → **ECR / bank file / Tally JV exported.**
5. **The hook:** dashboard flashes "3 nursing registrations expire in 30
   days" → click → license tracker → "no generic HRMS does this."

---

## 6. ⚠️ Risk: "full statutory in MVP"

The stakeholder decision (§11) puts full Indian statutory in the MVP. This
is the strongest possible pitch to a compliance-minded buyer, with real
implications to manage:

1. **Verification is a critical-path, pre-build task.** Every rate, slab,
   threshold and cycle (PF 12% / ~13.15% employer; ESIC ≤ ₹21,000 @
   0.75% / 3.25%; PT state slabs; LWF cycles; TDS new vs old regime) must
   be confirmed against **EPFO / ESIC / state PT & LWF / Income-Tax primary
   portals** — vendor blogs lag rate notifications, and several changed in
   2024–2026. **Note: UP (all three Regency cities) currently levies no
   Professional Tax** — but we build the state-configurable engine anyway
   and demo it with a PT-levying state for expansion credibility.
2. **Filing-file formats have exact specs** — EPFO ECR text layout, ESIC
   return, NSDL 24Q (FVU), Form 16 — that need real format references.
   Budget for this; it is fiddly.
3. **Build statutory as effective-dated, table-driven config** from day one.
   The research flagged PT/LWF as the #1 payroll bug source because they
   are state-specific and frequently revised. Never hard-code a rate.
4. **Timeline:** this is materially larger than an engine-only MVP. Worth it
   for the pitch; expectations should reflect the added statutory + format
   work.

---

## 7. Build sequence (Phase 1)

| Stage | Work | Depends on |
|---|---|---|
| **S0 — Foundations** | `/new-portal employee` scaffold; add `hr_manager`/`payroll_admin`/`employee` roles; `EmployeeGuard`/`HRGuard`/`PayrollGuard`; seed staff accounts; i18n namespaces. **Parallel: statutory rate/format verification spike.** | — |
| **S1 — Employee master** | `employees`, `departments`, `designations`, `employee_documents`, `employee_licenses`, staff-health fields; HR onboard screen; seed clinical employees from existing `Doctor` rows | S0 |
| **S2 — Attendance + Leave** | `shifts`/`shift_assignments`/`attendance_records`; `leave_types`/`leave_balances`/`leave_requests`; accrual job; approval workflows | S1 |
| **S3 — Payroll engine** | `salary_structures`/`salary_components`/`payroll_runs`/`payslips`; formula engine; consume S2 data; bilingual payslip PDF | S2 |
| **S4 — Statutory** | Effective-dated config tables; PF/ESIC/PT/LWF/TDS computation + file generators; Form 16; bank file; Tally JV | S3 + verification |
| **S5 — ESS + moat teasers** | Employee/manager ESS pages; license tracker + scanner job; read-only roster grid; manager approval dashboards | S1–S4 |
| **S6 — Demo polish** | Seed realistic Regency data (3 branches, wards, clinical + non-clinical staff), storyboard rehearsal, audit/DPDP verification, test coverage ≥ 70% | all |

Each stage uses the canonical router→service→model→schema→test pattern +
an Alembic migration (0028+), and runs through the
`document-fullstack-codebase` skill before coding (per root CLAUDE.md).

---

## 8. 🟡 Phase 2 — Compliance depth + talent lifecycle

- **Statutory hardening:** edge cases, multi-state expansion, return
  reconciliation, prior-period arrears.
- **Attendance v2:** mobile geo-fenced + selfie/face, biometric device
  integration, **WhatsApp payslip delivery.**
- **Recruitment/ATS + Onboarding** (resume parsing = first AI feature,
  HITL-gated).
- **Performance** (OKR/continuous + appraisal), **Training/L&D**,
  **Reimbursements**, **Loans**, **Exit + auto-FnF.**
- **Analytics dashboards** + first AI assists (attrition prediction,
  payroll anomaly detection) — all routed through the existing HITL
  accept/reject gate and `audit_logs`.
- **Real staff SSO** replacing seeded accounts.

---

## 9. 🔵 Phase 3 — The healthcare moat

- **Credentialing & Privileging** (doctors / nursing / para-clinical) per
  NABH HRM — verify → grant scoped privileges → periodic re-verify, with
  HITL sign-off.
- **Clinical duty rostering** for 24×7 wards with **skill-mix safety
  enforcement** (flag unsafe shifts), shift swaps, mobile.
- **On-call / emergency duty allocation; locum / contract clinician
  management.**
- **CME / CPD tracking** wired to license-renewal eligibility.
- **Full NABH HRM evidence pack** + workforce productivity / compliance
  dashboards.
- **HR copilot chatbot** — reuse the Aria / LangGraph stack already in the
  repo.

---

## 10. Cross-cutting principles (all phases)

- **HITL everywhere AI touches** — resume parsing, attrition, anomaly
  detection, credential-verification assist all pass the accept/reject gate
  (root rule #2).
- **DPDP / IT Act** — consent with timestamp + policy version; HR mutations
  → `audit_logs`; payroll/credential PII encrypted; documented retention.
- **Statutory = data, not code** — every rate/slab effective-dated +
  table-driven.
- **Mobile-first ESS**, en/hi parity, portable ORM types only, money in
  paise.
- **Verify before building** — all statutory rates re-checked against
  primary government portals; NABH HRM objective-element wording confirmed
  against the official 6th-ed PDF (research used secondary summaries).

---

## 11. Locked decisions (stakeholder)

| # | Decision | Choice |
|---|---|---|
| 1 | **Payroll scope in MVP** | **Full Indian statutory in MVP** — PF ECR, ESIC, PT (state-configurable), LWF, TDS/24Q, Form 16, gratuity, bank file, Tally JV (with the §6 verification caveats) |
| 2 | **Healthcare-moat teasers in MVP** | **All three** — license/registration expiry tracker · NABH personal file + staff health · read-only 24×7 roster preview |
| 3 | **Staff authentication for MVP** | **Seeded staff accounts**; real SSO deferred to Phase 2 |

---

## 12. Open items to confirm before/at build time

- Statutory rates/slabs/cycles verified against EPFO / ESIC / state /
  Income-Tax primary portals (PT/LWF especially).
- Exact filing-file formats: EPFO ECR layout, ESIC return, NSDL 24Q (FVU),
  Form 16.
- NABH HRM objective-element wording confirmed against the official 6th-ed
  (Jan 2025) standards PDF.
- PII encryption approach for statutory IDs / bank details at rest.
- Whether the HR admin surface lives under the existing `(admin)` group or a
  dedicated `(hr)` group (leaning `(admin)` to reuse `AdminGuard`).

---

## 13. Sources (market analysis)

Global / mid-market HCM: Workday · SAP SuccessFactors · Oracle Fusion HCM ·
Rippling · Deel · BambooHR · Personio (Outsail, Futurum survey, Calamari).
India HRMS: Darwinbox · Keka · greytHR · Zoho People · RazorpayX Payroll ·
Kredily · HROne · Pocket HRMS · sumHR · PeopleStrong / ZingHR.
India statutory: SalaryBox, IncorpX, ADP India, ClearTax, Zoho Payroll,
Simpliance, BharatPayroll (PF/EPFO ECR, ESIC, PT, LWF, TDS/24Q/26Q,
Form 16, gratuity, bonus, Shops & Establishments).
NABH / healthcare workforce: NABH official, HospitalHR (NABH HRM
standards), NABH HRM 6th-ed summary; rostering/credentialing — RosterLab,
Shiftboard, Snap Schedule, Healthcarousel; CME — IJCP, Medvarsity.
Modern UX / AI: Keka, Qandle, Hono, nasscom, SalaryBox.

> **Accuracy flags:** all statutory rates/thresholds/dates are from
> vendor/aggregator sources and **must be re-verified against primary
> government portals before coding** (several changed 2024–2026). UP
> currently does not levy Professional Tax. NABH HRM standard numbering is
> from secondary summaries — confirm against the official 6th-ed PDF. No
> existing Indian product bundles NABH credentialing + Indian payroll +
> clinical rostering — treat that integration as a custom build, not a buy.

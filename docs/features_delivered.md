## 1. Features & Modules — Delivered to Date

Each row is a feature that exists, compiles, and is reachable in the
running app today.

### 1.1 Public marketing site
- **What** — Landing site for unauthenticated visitors. Home / specialties / hospitals / doctor discovery / appointment intake / public grievance form / staff login portal.
- **Files** — `frontend/app/(public)/*`, `backend/app/routers/hospitals.py`, `routers/specialties.py`, `routers/doctors.py`, `routers/grievance.py`.
- **Usage** — Visit `http://localhost:3000/home`. No login required.
- **Status** — Complete.
- **Limitations** — Doctor list is paginated client-side only; backend supports `?page=&size=` but the UI doesn't expose paging controls yet on every list.

### 1.2 Patient registration & address + DPDP consent
- **What** — Self-service patient sign-up with mobile + password, structured Indian address fields, and three explicit DPDP-Act-2023 consents (data processing required; marketing + ABDM sharing optional).
- **Files** — `backend/app/services/auth_service.register_patient`, `backend/app/models/patient.py` (address + consent columns), `frontend/app/(portal)/portal/register/page.tsx`.
- **Status** — Complete. DPDP consent capture detailed in [`docs/compliance.md`](./compliance.md).

### 1.3 Patient OTP login + JWT auth
- **What** — Mobile + password → 6-digit OTP → JWT (access + refresh). Access lifetime 24 h, refresh 30 d. Single-flight token refresh on 401.
- **Files** — `backend/app/routers/auth.py`, `services/auth_service.py`, `frontend/lib/api.ts` (`request()` retry logic), `frontend/lib/store.ts` (Zustand `persist`).
- **Status** — Complete. Dev OTP surfaced in stdout + API response when `APP_ENV=development`.

### 1.4 Patient portal dashboard
- **What** — Composite landing for signed-in patients — health-score ring (LangGraph-backed), vitals snapshot, upcoming appointments, active medications, recent lab reports, active prescriptions, pending bills, notification badge, 8-tile quick-access grid.
- **Files** — `frontend/app/(portal)/portal/page.tsx`, `backend/app/routers/patients.py` (`/me/dashboard`), `services/patient_service.get_dashboard`.
- **Status** — Complete.

### 1.5 Vitals / Medications / Records (portal)
- **What** — Vitals history (table + 4-vital sparkline), active + historical medications with refill-due flags, structured health records.
- **Files** — `frontend/app/(portal)/portal/vitals/page.tsx`, `medications/page.tsx`, `records/page.tsx`. Backend: `services/patient_service.py`.
- **Status** — Complete.

### 1.6 Appointment booking & management
- **What** — Slot listing per doctor + date, 3-step booking wizard, list-by-status (upcoming/past/cancelled), cancel-with-reason. Caregiver-aware (`POST /api/appointments` honours `X-Acting-For`).
- **Files** — `backend/app/routers/appointments.py`, `services/appointment_service.py`, `frontend/app/(portal)/portal/appointments/page.tsx` + `new/page.tsx`.
- **Status** — Complete.

### 1.7 Lab Reports module
- **What** — Patient view of panel-level lab reports with per-test result rows (LOINC-coded, color-coded vs reference range), AI summary card, critical-value indicators, trending chart per LOINC.
- **Lifecycle** — `processing → results_entered → released → viewed` (auto on first open).
- **Files** — `backend/app/routers/lab_reports.py`, `services/lab_report_service.py`, `frontend/app/(portal)/portal/reports/page.tsx`.
- **Status** — Complete. Patient endpoints in [`docs/api_reference.md`](./api_reference.md); full lab design in [`docs/lab-pathology-portal-design.md`](./lab-pathology-portal-design.md).

### 1.8 Prescriptions + refills + pharmacy fulfilment
- **What** — Patient list/detail, refill request, refill history. Pharmacy queue with fulfilment state machine.
- **Lifecycle** — Prescription: `draft → active → expired | cancelled`. Fulfilment: `pending → dispensing → ready → collected`. Refill: `pending → approved | rejected`.
- **Files** — `backend/app/routers/prescriptions.py`, `routers/pharmacy.py`, `services/prescription_service.py`, `frontend/app/(portal)/portal/prescriptions/page.tsx`, `frontend/app/(admin)/pharmacy/page.tsx`.
- **Status** — Complete. See [`docs/api_reference.md`](./api_reference.md) + pharmacy MVP §1.16 below.

### 1.9 Billing & Payments
- **What** — Per-patient invoice list, invoice detail with line items + payment history, summary (total billed/paid/outstanding). Print-friendly invoice view.
- **Lifecycle** — `unpaid → partial → paid`.
- **Files** — `backend/app/routers/billing.py`, `services/billing_service.py`, `frontend/app/(portal)/portal/billing/page.tsx`.
- **Status** — Complete (legacy patient invoice view). Superseded by the Billing & Payments programme — see §1.22 + [`docs/billing-payments-portal-design.md`](./billing-payments-portal-design.md).

### 1.10 Notifications (patient portal)
- **What** — 12 event types (appointment / lab / prescription / refill / billing / discharge / general). List view, mark read / mark all, unread badge on header bell, 30-second polling.
- **Files** — `backend/app/routers/notifications.py`, `services/notification_service.py`, `frontend/app/(portal)/portal/notifications/page.tsx`, `frontend/components/patient/shell/PatientHeader.tsx` (bell).
- **Status** — Complete.

### 1.11 AI health-score + insights (`/me/ai-insights/regenerate`)
- **What** — LangGraph pipeline over real patient data: `gather_patient_snapshot → score_node → summarise_node`. Returns `{score, delta, summary, factors[], generated_at, model, ai_enabled}` in English or Hindi.
- **Files** — `backend/app/ai/health_insights/*`, `services/health_insights_service.py`.
- **Status** — Complete; deterministic fallback when `OPENAI_API_KEY` is empty.

### 1.12 Caregiver subsystem
- **What** — One account manages multiple dependents with DPDP-compliant OTP consent, 9-flag granular permissions, audit log, in-header `ProfileSwitcher`, sticky `ManagingBanner`, `X-Acting-For` request header that the backend validates against an active relationship.
- **Files** — `backend/app/routers/caregivers.py`, `services/caregiver_service.py`, `models/caregiver.py`, `frontend/components/caregiver/ProfileSwitcher.tsx`, `frontend/app/(portal)/portal/caregiver/dependents/*`.
- **Status** — Core flows complete; Aadhaar OTP, ABDM linking, document upload, DLT SMS, admin review panel are stubbed with `TODO` markers — see [`docs/known_issues.md`](./known_issues.md) §7.2.

### 1.13 Aria AI chatbot
- **What** — LangGraph + OpenAI GPT-4o-mini chatbot with vectorless BM25 RAG, voice (Whisper STT + TTS), DPDP consent gating, in-chat 3-step appointment booking. 8 endpoints.
- **Files** — `backend/app/aria/*`, `routers/aria.py`, `services/aria_service.py`, `frontend/components/aria/*`.
- **Status** — Complete. Aria graph map in [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §7.2.

### 1.14 Doctor's portal
- **What** — OPD queue (status machine), clinical canvas (vitals / meds / history tabs), SOAP authoring (manual / voice / AI-streaming HITL), e-prescriptions with AI drug-interaction checks, IPD admissions with AI discharge summaries, weekly schedule + block-time, notifications, 29 clinical templates across 17 specialties.
- **Files** — `backend/app/routers/doctor_portal.py` (60+ endpoints), `services/doctor_service.py`, `frontend/app/(doctor)/doctor/*`, `frontend/components/doctor/*`.
- **Status** — Complete. Feature map in [`frontend/ARCHITECTURE.md`](../frontend/ARCHITECTURE.md) §8.

### 1.15 Operations Command Centre (redesigned Jul 2026)
- **What** — Multi-page leadership command centre. `/operations`: cross-facility network band (click-to-drill), KPI band, 24-h census + 7-day occupancy trends, patient-flow funnel, department heat list, live IPD capacity, cross-portal service-line tiles (lab TAT / pharmacy / blood bank / staffing), finance pulse. `/operations/alerts`: alert lifecycle (new→acknowledged→resolved) with assignment, severity filters, resolved history, and HITL-gated AI recommendations (explicit accept/dismiss). `/operations/flow`: ward bed board, evening capacity forecast, ED snapshot with triage mix, OT utilisation.
- **Files** — `backend/app/routers/operations.py` (incl. combined `GET /api/operations/dashboard`), `services/operations_service.py`, `schemas/operations.py`, `models/operations_metric.py`; `frontend/app/(admin)/operations/{page,alerts/page,flow/page}.tsx`, `frontend/components/operations/*`, `frontend/mocks/handlers/operations.ts` (cohesive three-facility demo dataset + in-memory alert mutations).
- **Background** — `metrics_jitter` APScheduler job mutates baselines every 30 s for the demo (see [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §8 background jobs); MSW layer adds its own jitter in `dev:mock`.
- **Status** — Complete (MVP). Backend persistence for alert lifecycle mutations + extended-panel ingestion are tracked follow-ups.

### 1.16 Pharmacy portal — MVP (B1–B4)

Full 10-feature pipeline shipped May 2026 (migration **0011**). Replaces
the legacy one-tab refill queue with a 3-lane priority dashboard,
validation pipeline, guided dispensing, FEFO inventory accounting,
emergency fast-track, substitution suggestions, public token display,
and an append-only audit trail.

| # | Feature | Where |
|---|---|---|
| F1 | **Live 3-lane queue** (P1 Emergency ≤ 5 min · P2 IPD ≤ 20 min · P3 OPD ≤ 45 min). Priority scoring = `lane_base + elapsed_seconds//5 + patient_flag_bonus` (senior +50, paediatric +75, post-surgery +200). Polls every 5 s. | `services/pharmacy_service.get_lane_grouped_queue`, `components/pharmacy/LaneQueueBoard.tsx` |
| F2 | **Validation pipeline** — 6 sequential checks: schema, drug-catalogue, safe-quantity, duplicate, drug-drug interaction, patient profile. Findings persisted as JSON. `WARN` proceeds with flag; `FAIL` routes to senior review; `CRITICAL` blocks. Auto-runs on first queue poll for any `pending` row. | `services/pharmacy_validation.py`, `components/pharmacy/ValidationFindings.tsx` |
| F3 | **Guided dispensing** — 3-panel layout: order header (left), barcode/code verify (centre), per-item checklist with batch + expiry (right). Auto-picks the order if status is still queued/validated/flagged. Reservation→consume FEFO accounting. | `app/(admin)/pharmacy/dispense/[id]/page.tsx` |
| F4 | **Patient tracking** — 5-step horizontal stepper (Received → Validated → Preparing → Ready → Delivered) with token + counter + invoice when ready, ETA countdown when in-flight. Polls every 5 s. | `app/(portal)/portal/pharmacy-orders/[id]/page.tsx` |
| F5 | **Emergency fast-track** — `POST /pharmacy/orders/emergency` lane=P1, `priority_score=99999`, SLA target 300 s. Red pulsing SLA countdown on dispense page; two-tone WebAudio beep on new emergency arrivals (respects `prefers-reduced-motion`). | `services/pharmacy_service.create_emergency_order`, `components/pharmacy/EmergencyOrderModal.tsx`, `LaneQueueBoard.playEmergencyBeep` |
| F6 | **Smart inventory** — KPI dashboard (SKUs / low / near-expiry / out / pending PRs), alert feed with one-click Raise PR (writes `purchase_requests` row + audit), live stock search. | `services/pharmacy_service.{get_inventory_summary,get_inventory_alerts,search_inventory}`, `(admin)/pharmacy/page.tsx#InventoryDashboard` |
| F7 | **Drug substitution** — when an item has no active batch, pharmacist sees ranked substitutes (generic / therapeutic / brand) with stock + price-delta + bioequivalence chips. Generic = pharmacist approves; therapeutic = `doctor_review_required=true`. | `services/pharmacy_service.{find_substitutes,propose_substitution}`, `components/pharmacy/SubstitutionPanel.tsx` |
| F8 | **Token + counter system** — auto-issued on `complete` via load-balanced counter allocation (least tokens today wins). Public TV display at `/pharmacy/counter-display` polls every 3 s, no auth, flash-on-change. | `services/pharmacy_service._assign_token` + `get_counter_display`, `(admin)/pharmacy/counter-display/page.tsx` |
| F9 | **Auto-invoice** — Invoice + InvoiceLineItem rows built from prescription items + drug-master prices + per-drug GST + senior/employee discount stub. Returned in the `complete` response. | `services/pharmacy_service._generate_invoice` |
| F10 | **Audit trail** — every state transition, scan, validation run, substitution decision, emergency creation, PR raise, and override writes a `audit_logs` row via `_audit()` helper. Searchable viewer at `/pharmacy/audit` (admin + pharmacist) with filter bar + paginated table. | `services/pharmacy_service._audit`, `services/pharmacy_service.list_audit_log`, `(admin)/pharmacy/audit/page.tsx` |

- **Files (additive)** — `backend/app/models/{drug,inventory,pharmacy}.py`, `backend/app/schemas/pharmacy.py`, `backend/app/services/{pharmacy_service,pharmacy_validation}.py`, `backend/app/routers/pharmacy.py` (rewritten — legacy `/queue` + `PATCH .../status` preserved), `backend/alembic/versions/0011_pharmacy_mvp_tables.py`, `backend/seed_pharmacy.py`, `frontend/components/pharmacy/{LaneQueueBoard,ValidationFindings,SubstitutionPanel,EmergencyOrderModal}.tsx`, `frontend/app/(admin)/pharmacy/{page,dispense/[id]/page,counter-display/page,audit/page}.tsx`, `frontend/app/(portal)/portal/pharmacy-orders/[id]/page.tsx`, `frontend/lib/api.ts` (4 new API blocks).
- **New roles** — `UserRole.senior_pharmacist`, `UserRole.inventory_manager` (used in seeded staff accounts; frontend `StaffRole` enum still lists only `pharmacist` — multi-tier guards land when senior approval UI ships).
- **Polling cadences** — queue 5 s · dispense order detail on-demand · patient tracking 5 s · counter-display 3 s · inventory 60 s · audit 30 s.
- **Demo data** — 50 drugs across 12 therapeutic classes, 19 known interactions, 450 inventory batches (3 per drug × 3 hospitals), 12 counters. Edge cases: Atorvastatin Lipitor at Kanpur = 0 stock, Metformin low at one batch, Amoxicillin Syrup near-expiry.
- **Status** — Complete. Frontend `StaffRole` typing update for senior_pharmacist + inventory_manager is the only follow-up.

### 1.17 Nurse portal + IPD (Phases 0–4)
- **What** — the in-patient bedside execution layer, backed by a real IPD source
  of truth. Five phases:
  - **P0 — IPD foundation:** `wards` / `beds` / `admissions` entities + bed-occupancy
    lifecycle (admit → transfer → discharge); the doctor portal's `/api/doctor/ipd`
    reads these tables (in-memory seed kept only as a fresh-DB fallback).
  - **P1 — Ward board & vitals:** NEWS2-cued bed-card board + a bedside vitals modal
    that writes the `vitals` table (`recorded_by=nurse`, °F→C); surfaces live in the
    doctor IPD canvas. Vitals gain `temperature_c` + `notes`.
  - **P2 — Tasks & handover:** nursing-task state machine (assign→start→complete) +
    structured **SBAR** shift handover with a HITL AI draft (assistive, never auto-saved).
  - **P3 — MAR:** active medications → a timed, idempotent administration schedule;
    a ward-wide "meds due" round signed off behind a **5-rights** check (given/held/missed).
  - **P4 — Care plans / I-O / escalation:** goal-intervention checklist, intake/output
    with a running balance, and a vitals-breach **escalation** auto-graded (server-side
    NEWS2) to the attending.
- **Files** — frontend `frontend/app/(admin)/nurse/page.tsx` + `nurseApi` in `lib/api.ts`
  (en/hi i18n under `t.nurse.*`). Backend `routers/ipd_admissions.py` (`/api/ipd/*`) +
  `routers/nurse_portal.py` (`/api/nurse/*`); services `ipd_service`, `nurse_service`,
  `nurse_task_service`, `nurse_mar_service`, `nurse_chart_service`; models
  `models/ipd.py` + `models/nursing.py`; migrations `0033–0037`.
- **Status** — ✅ Live. All mutations audited; AI handover draft is HITL-gated.
  Endpoints in [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §4; tables in
  [`docs/database_schema.md`](./database_schema.md).

### 1.18 Grievance system
- **What** — Public submission form + admin queue + status workflow.
- **Files** — `backend/app/routers/grievance.py`, `models/grievance_ticket.py`, `frontend/app/(public)/grievance/page.tsx`, `frontend/app/(admin)/admin/grievances/page.tsx`.
- **Status** — Complete. Grievance router in [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §4.

### 1.19 Staff hub (`/staff-portal`)
- **What** — Registry-driven mission control after unified staff login: time-aware greeting, a search bar that opens the shell's Ctrl/⌘+K command palette, role-aware portal tiles grouped by domain (Clinical / Operations & front office / Business & supply / Workforce), and a subdued "More portals" strip for role-locked tiles. Tiles include Aria Command Centre + AI Analytics.
- **Files** — `frontend/app/(admin)/staff-portal/page.tsx` (tiles render from `frontend/lib/staff/registry.ts`).
- **Status** — Complete (redesigned in the staff-portals redesign, §1.27).

### 1.20 Doctor CSV import script
- **What** — One-shot CLI to bulk-load doctors from a CSV (real Regency dataset). Pushes to Postgres + Meili.
- **Files** — `backend/scripts/import_doctors_csv.py`.
- **Status** — Complete; idempotent on `registration_number`.

### 1.21 Front Desk (Reception) portal (M19.10)
- **What** — Reception dashboard (today's counts + per-doctor strip), patient register/search (staff no-OTP), OPD/Teleconsult booking with walk-in override, check-in board, consultation-fee collection with printable invoice, availability enquiry.
- **Files** — `backend/app/routers/front_desk.py`, `services/front_desk_service.py`, `frontend/app/(frontdesk)/frontdesk/*`.
- **Roles** — `front_desk`, `admin`.
- **Status** — Complete; covered in `docs/changelog.md` (M19.10).

### 1.22 Billing & Payments programme (E1–E6)
The financial backbone of the platform. Money is stored as **integer paise**
end-to-end; clinical/ops modules post **charges** to a **billing account** and
billing owns the **invoice**. See `docs/billing-payments-portal-design.md` for
the full design, and `docs/api_reference.md §2.8` + `docs/database_schema.md §3.8`.

| Epic | What shipped | Key files |
|---|---|---|
| **E1** | All invoice/payment money → integer **paise**; `formatINR` at the UI edge. | migration `0016`, `services/billing/money.py` |
| **E2** | **Tariff master** + rate plans + payers + price resolver; admin **Billing Configuration** screen (`/billing`). | `models/billing_catalog.py`, `services/billing/tariff_service.py`, `routers/billing_config.py`, `(admin)/billing/page.tsx` |
| **E3** | **BillingAccount + Charge** accrual ledger + consolidated writer; front-desk + pharmacy rerouted through it; patient billing reads **secured**. | `models/billing_account.py`, `services/billing/account_service.py`, migration `0018` |
| **E4** | **Billing desk** — dashboard, accounts list/detail, **counter collection** + receipt, discounts (role-limited) + refunds, **day-close**. New roles `cashier` / `billing_exec` / `finance`. | `services/billing/portal_service.py`, `routers/billing_portal.py`, `(admin)/billing/{dashboard,accounts,day-close}/*` |
| **E5** | **IPD running bills** — `account_type=ipd`, **advances/deposits**, **packages**, **discharge** settlement; catalogue charge picker. | migration `0019`, `models/package.py`, `services/billing/package_service.py` |
| **E6** | **Insurance / TPA cashless claims** — eligibility → preauth → submitted → queried → approved → settled\|denied, with event history + co-pay; settlement posts an `insurance` payment to the account. NHCX-shaped payload. | migration `0020`, `models/insurance_claim.py`, `services/billing/claim_service.py`, `routers/billing_claims.py`, `(admin)/billing/claims/*` |

- **Roles** — config: `admin`/`finance`; desk + claims: `cashier`/`billing_exec`/`finance`/`admin`.
- **Tests** — `backend/tests/test_billing_{money,account,portal,ipd,claims}.py`.
- **Status** — MVP (E1–E6) complete. Post-MVP: online payments (Razorpay), AR/collections + reports, corporate statements, PM-JAY/NHCX connectors, GST e-invoice, full multi-tenant isolation.

---

### 1.23 Blood Bank portal (Phases 0–3b)
Greenfield, self-contained blood-bank subsystem. Donors are a **separate
entity** with an optional patient link; typing + TTI screening and crossmatch
run **inside** the blood bank. Two human-in-the-loop release gates — neither
units nor transfusions are ever auto-released. Backend `routers/blood_bank.py`;
frontend route group `(blood-bank)` (rose accent). Deep design:
`backend/ARCHITECTURE.md §13`; tables in `docs/database_schema.md §3.12`;
endpoints in `docs/api_reference.md §2.19`.

| Phase | What shipped | Key files |
|---|---|---|
| **P0–1** | Donor registry + deferral register + eligibility; donation + pre-donation vitals; component separation (component-specific expiry); self-contained ABO + 5 mandatory TTI markers with **officer HITL release** (reactive can never release); FEFO inventory + discard; dashboard. New roles `blood_bank_technician` / `blood_bank_officer`. | migration `0038`, `models/blood_bank.py`, `services/blood_donor_service.py` + `blood_inventory_service.py`, `(blood-bank)/blood-bank/{page,donors,donations,screening,inventory}` |
| **P2** | Clinical transfusion loop: request → reserve ABO/Rh-compatible stock → **crossmatch HITL** → issue (billing charge in paise) → bedside start/complete → adverse-reaction (haemovigilance). | migration `0039`, `services/blood_request_service.py`, `(blood-bank)/blood-bank/requests/*` |
| **P3** | Analytics (collection vs demand, wastage, vein-to-issue TAT, retention, distributions, daily trend), operational alerts (low stock / expiring / recall), eRaktKosh/NABH CSV exports. | `services/blood_analytics_service.py`, `(blood-bank)/blood-bank/analytics` |
| **P3b** | Donation camps (drives + collection-vs-target); public PII-free availability widget; caregiver-aware patient donor card + request tracking. | migration `0040`, `services/blood_camp_service.py`, `(blood-bank)/blood-bank/camps`, `(public)/blood-availability`, `(portal)/portal/blood` |

- **Compliance** — DPDP donor consent (policy version + timestamp); every mutation writes `audit_logs`; patient reads caregiver-aware via `get_active_patient_id`. Mandatory TTI panel + component shelf life align with the Drugs & Cosmetics Act / NABH; CSV registers align with eRaktKosh.
- **Tests** — `backend/tests/test_blood_bank{,_transfusion,_analytics,_camps,_patient_public}.py` (21 e2e).
- **Status** — Phases 0–3b complete. Deferred: DLT-registered **SMS dispatch** of alerts (the in-app alerts surface covers the operational need).

---

### 1.24 Employee/HR & Workforce ERP
Native HR platform for the people who run the hospitals — staff existed only as
`User` rows before. Reuses the existing audit/consent/JWT/i18n/job plumbing.
New roles `employee` / `hr_manager` / `payroll_admin`; ESS portal `(employee)`
(blue accent) + HR admin under `(admin)/hr/*`. Blueprint:
`docs/employee-hr-erp-portal-design.md`.

**MVP core (S0–S4.2)** — employee master / NABH personal file (PII minimised:
Aadhaar/bank last-4, PAN masked), attendance + leave, **full Indian statutory
payroll** (PF/ESIC/PT/LWF/TDS, effective-dated table-driven config, Form 16 +
24Q + ECR/ESIC/Form 16-B exports, money in paise), ESS (profile/attendance/
leave/payslips), plus the three moat *teasers* (licence-expiry tracker, staff
health, read-only roster). Migrations `0028–0032`.

**Phase 2 — compliance depth + talent lifecycle + first AI** (migrations
`0045–0053`). The full talent lifecycle chained end-to-end (**onboarding creates
the employee → … → exit/FnF retires it**) plus four HITL-gated AI assists.
Blueprint §8. Money in integer paise; ESS surfaces gated by `get_current_employee`,
admin by `get_current_hr`.

| Module | What shipped | Key files |
|---|---|---|
| **Recruitment / ATS** | Job requisitions + candidates; **AI résumé parsing** drafts structured fields that are never auto-saved — HR accepts/edits/rejects (HITL). | migration `0045`, `models/recruitment.py`, `services/recruitment_service.py`, `(admin)/hr/recruitment` |
| **Payroll anomaly detection** | Per-run statistical scan (z-score / month-on-month swing / negative-net) + an advisory LLM briefing; each anomaly HITL acknowledge/dismiss. | migration `0046`, `models/payroll_anomaly.py`, `services/payroll_anomaly_service.py`, `(admin)/hr/payroll/anomalies` |
| **Performance / PMS** | Appraisal cycle → appraisal (goals/KRAs) → **employee self-review** (ESS) → **manager review** with an **AI-drafted summary** staged `pending` until accepted (HITL) → weighted overall. Feeds NABH **`HRM.APPRAISAL`**. | migration `0047`, `models/performance.py`, `services/performance_service.py`, `(admin)/hr/performance`, ESS `(employee)/employee/performance` |
| **Training / L&D** | Course catalogue (mandatory + validity recurrence) → scheduled sessions → nominations → completion (computes `expires_on`). Feeds NABH **`HRM.TRAINING`**. | migration `0048`, `models/training.py`, `services/training_service.py`, `(admin)/hr/training`, ESS `(employee)/employee/training` |
| **Onboarding** | Pre-join case + seeded checklist; documents submitted (label only — DPDP) and **human-verified**; completion **converts the case into an `Employee`**. | migration `0049`, `models/onboarding.py`, `services/onboarding_service.py`, `(admin)/hr/onboarding` |
| **Reimbursements** | ESS expense claims (line items, paise) → submit → HR approve (in full or reduced) / reject / mark paid. | migration `0050`, `models/reimbursement.py`, `services/reimbursement_service.py`, `(admin)/hr/reimbursements`, ESS `(employee)/employee/reimbursements` |
| **Loans / advances** | ESS request → HR approve (flat-interest EMI) → disburse (generates the EMI schedule) → record repayments → auto-close. | migration `0051`, `models/loan.py`, `services/loan_service.py`, `(admin)/hr/loans`, ESS `(employee)/employee/loans` |
| **Exit + auto-FnF** | Exit case → department clearance checklist → FnF settlement that **auto-pulls** outstanding active loans (recovery) + approved-unpaid reimbursements (payable) → approve → pay → Employee `exited`. | migration `0052`, `models/exit_.py`, `services/exit_service.py`, `(admin)/hr/exits` |
| **Attrition prediction** | Heuristic flight-risk scan over active staff (appraisal / loan / training / tenure signals) + an advisory LLM briefing; per risk an **AI-drafted retention action** is staged `pending` and adopted on *acknowledge* / discarded on *dismiss* (HITL). | migration `0053`, `models/attrition.py`, `services/attrition_service.py`, `(admin)/hr/attrition` |

- **AI + HITL** — résumé parsing, payroll anomaly, appraisal summary and the
  attrition retention action are all reached via `app.ai.get_llm_client`
  (offline demo branch) and never auto-applied: each LLM-drafted mutation passes
  the accept/reject gate (root rule #2). i18n parity for
  `t.{performance,training,onboarding,reimbursements,loans,exits,attrition}.*`.
- **Cross-module reconciliation** — Onboarding creates the employee; Exit/FnF
  closes the ledger by reading the Loans + Reimbursements modules directly.
- **Tests** — `backend/tests/test_{performance,training,onboarding,reimbursement,
  loan,exit,attrition}.py` (35+ e2e), incl. the auto-FnF reconciliation, the
  EMI-schedule math, and the AI-summary / retention-action HITL accept-vs-reject
  paths.

**Phase 3 — the healthcare moat** (the differentiation no Indian HRMS bundles).
Four slices chained into one HITL-gated, audited flow. Deep design:
`backend/ARCHITECTURE.md §14`; blueprint §9.

| Slice | What shipped | Key files |
|---|---|---|
| **S1 Credentialing & Privileging** | Privilege catalogue; credentialing dossiers (verify/reject HITL, periodic `valid_until` re-verify); privilege grants (request → grant/deny/revoke). **A privilege is granted only to a clinician with a current *verified* credentialing record** — never auto-granted. | migration `0041`, `models/credentialing.py`, `services/credentialing_service.py`, `(admin)/hr/credentialing`, ESS `(employee)/employee/credentials` |
| **S2 Clinical rostering + skill-mix safety** | Per ward × shift `StaffingRequirement` (head-count floors + a required privilege); `evaluate_safety` flags each shift `safe`/`understaffed`/**`unsafe`** (unsafe = required privilege not held by anyone on duty) — wiring the roster to the S1 data. | migration `0042`, `models/rostering.py`, `services/rostering_service.py`, `(admin)/hr/rostering` |
| **S3 On-call duty + CME/CPD** | On-call rota (primary/backup/specialist); CME credit log tagged to a licence type, rolled up per clinician vs an **illustrative** renewal target → eligible / shortfall. | migration `0043`, `models/duty.py`, `services/{oncall,cme}_service.py`, `(admin)/hr/duty` |
| **S4 Locum / contract clinician** | Engagement lifecycle (`proposed → credentialing → active → completed/cancelled`); **activation reuses the S1 credential gate**; per-session pay (rate × units, flat for `fixed`; paise) + payable roll-up. | migration `0044`, `models/locum.py`, `services/locum_service.py`, `(admin)/hr/locum` |

- **Compliance** — every HR mutation → `audit_logs`; role-gated via
  `get_current_hr` / `get_current_employee`; PII minimised; HITL on every gated
  write (root rule #2). i18n parity (`t.{credentialing,duty,locum,rostering}.*`
  en + hi). Money in integer paise.
- **Tests** — `backend/tests/test_{credentialing,rostering,duty,locum}.py`
  (19 e2e), incl. the moat cases (grant blocked without credentialing; roster
  `unsafe → safe` once credentialed; locum activation gated). 48 HR-programme
  tests green.
- **Status** — MVP S0–S4.2 + **Phase 2 (talent lifecycle + AI, migrations
  0045–0053)** + Phase 3 S1–S4 complete; NABH A3 evidence pack extended with
  `HRM.APPRAISAL` + `HRM.TRAINING`; HR copilot live. Deferred: wiring the
  expiry/eligibility checks to background jobs (credentialing re-verify, CME
  shortfall, licence expiry, training-renewal + attrition-scan schedules).

---


### 1.25 Inventory portal (Phases 1–6)
General (non-drug) hospital supply chain — consumables, surgical, equipment,
reagents, linen, PPE, instruments, implants, stationery. **Drug stock stays in
the Pharmacy portal**; this domain never touches it. Batch-as-atomic-unit
(FEFO, recall-safe); separation of duties on every approval; HITL on the AI
forecast. Backend `routers/inventory_portal.py` (one module, 7 services);
frontend route group `(admin)/inventory`. Deep design:
`backend/ARCHITECTURE.md §15`; tables in `docs/database_schema.md §3.14`;
endpoints in `docs/api_reference.md §2.21`.

| Phase | What shipped | Key files |
|---|---|---|
| **P1** | Item/SKU master (faceted search, bilingual, ABC/cold-chain/controlled flags), per-hospital store hierarchy, batch stock (single-source on-hand roll-up), KPI dashboard + at-risk zone. New roles `store_keeper` / `procurement_officer`. | migration `0054`, `models/inventory_portal.py`, `services/inventory_portal_service.py`, `(admin)/inventory/{page,items}` |
| **P2** | Vendor master; goods receipt (GRN) that upserts batches; **GS1 (DataMatrix/GS1-128) scan-to-fill** at receiving. | migration `0055`, `services/inventory_procurement_service.py`, `(admin)/inventory/{vendors,receive}` |
| **P3** | Indents (raise→approve→issue) with a shared **FEFO inter-store transfer engine** (batch identity preserved); cycle counting (snapshot→count→complete variance write-back). SoD: approver ≠ raiser. | migration `0056`, `services/inventory_movement_service.py`, `(admin)/inventory/{indents,counts,counts/[id]}` |
| **P4** | Reorder suggestions (open-PO suppression); purchase requisition → approve → **convert to PO**; PO lifecycle (approve SoD → send → cancel); receive-against-PO bumps received qty/status; vendor returns (FEFO/specific-batch). | migration `0057`, `services/inventory_purchasing_service.py`, `(admin)/inventory/{requisitions,purchase-orders,returns}` |
| **P5** | Tiered expiry report (expired/≤7/≤30/≤90); recall (quarantines matching batches across stores) + **batch trace** (locations + GRN provenance); cold-chain excursion register (auto-quarantine → release/discard); controlled-substance register (Schedule H1/X & NDPS movement ledger). | migration `0058`, `services/inventory_compliance_service.py`, `(admin)/inventory/{expiry,recalls,cold-chain,controlled}` |
| **P6** | Analytics (value-by-category, ABC distribution, fast/slow movers), daily at-risk digest, CSV exports (valuation, expiry), **AI demand-forecast (HITL)** — statistical reorder qty + LLM briefing; accept raises a draft requisition, never auto-orders. | migration `0059`, `services/inventory_analytics_service.py` + `inventory_forecast_service.py`, `(admin)/inventory/{analytics,forecasts}` |

- **Compliance & safety** — every mutation writes `audit_logs`; approvals enforce separation of duties (approver ≠ raiser → 403); AI output is gated (root rule #2 — suggestions only, never auto-saved/auto-ordered); recall/cold-chain align with CDSCO recall classes + cold-chain quarantine; controlled register supports Schedule H1/X & NDPS oversight. Portable ORM types; money in integer paise; full English/Hindi i18n parity.
- **Tests** — `backend/tests/test_inventory_{portal,procurement,movement,purchasing,compliance,analytics}.py` (38 e2e).
- **Status** — Phases 1–6 complete. Deferred (not scheduled): barcode/label printing, offline PWA scanning, real notification-channel dispatch (SMS/WhatsApp) via the platform notification layer, ABDM/UDI hooks.

---

### 1.26 Aria-Voice telephony agent + Command Centre (Phases 1–3)
The standalone Sarvam/Exotel voice support agent ("**Aria-Voice**"), integrated
into the monorepo as a **Pipecat sidecar** (`voice/`, port 8001) with full call
persistence, a **Command Centre** ops dashboard, and an offline-first
**post-call analytics** pipeline. Sovereign by design — the voice path is
Sarvam-only (no foreign inference in the loop, DPDP); the OpenAI Aria-Chat is
never used for caller speech (only its plain-DB `booking/search` for live doctor
data). Deep design `backend/ARCHITECTURE.md §16` + `frontend/ARCHITECTURE.md
§11.9`; tables `docs/database_schema.md §3.15`; endpoints `docs/api_reference.md
§2.22`. Live-call test runbook: `voice/README.md`.

| Phase | What shipped | Key files |
|---|---|---|
| **P1** | Sidecar reports call lifecycle + transcript + health to the portal; 4 tables (`voice_calls`/`_turns`/`_analytics`/`_agent_health`); `/api/voice` ingest (shared-secret, idempotent on `call_sid`) + role-gated reads + SSE live stream; new role `command_centre`; **DPDP** caller masking + salted hash + consent. | migration `0063`, `models/voice_call.py`, `routers/voice.py`, `services/voice_service.py`, `voice/{server,bot,knowledge,portal_client}.py` |
| **P2** | Command Centre `(command-centre)/command-centre` (light, aligned with the staff portals): Live Call Monitor (SSE), Call History + drill-down, Analytics Overview (real KPIs + charts), Agent Health. Bilingual (en+hi). | `(command-centre)/command-centre/page.tsx`, `components/voice/*`, `voiceApi` + `lib/hooks/useVoice.ts` |
| **P3** | Post-call analytics: intent · sentiment · entities · resolution · flags · summary. Rule-based (always) + optional on-device **Ollama** (`VOICE_ANALYTICS_MODEL`); immediate on call-end + periodic sweeper; idempotent; reconciles call outcome. | `services/voice_analytics_service.py`, `ai/ollama_client.py`, `tasks/voice_analytics_drain.py` |

- **Sovereignty & DPDP** — voice loop Sarvam-only; analytics on-device (rules/Ollama), never OpenAI; no raw caller number stored (masked + salted hash); consent captured with policy version; auto-persisted telemetry (no HITL — never writes a patient record).
- **Tests** — `backend/tests/test_voice.py` (7) + `backend/tests/test_voice_analytics.py` (5).
- **Status** — Phases 1–3 complete. Follow-ups (not gaps): per-turn Sarvam latency capture into `voice_call_turns`/health, pull an Ollama model for higher-quality analysis, live-call validation on-device. Human-transfer (Exotel Passthru) deferred — escalation = flag + callback. (The `staff-portal` nav card landed with the staff-portals redesign, §1.27.)

### 1.27 Unified staff shell — staff-portals redesign
- **What** — One config-driven chrome for every staff surface behind Staff Login: dark navigation rail with per-portal accent and grouped nav (collapsible to icons), glass topbar (breadcrumb · visible global search + Ctrl/⌘+K command palette · live clock · language toggle · context/bell slots · consolidated profile dropdown), and a full-nav mobile drawer. Pharmacy, Billing, HR (18 pages), and Inventory (16 pages) gained persistent sidebars for the first time via a path-aware `(admin)` layout; the pharmacy counter TV display now renders chrome-free. The command palette jumps to any page in any role-permitted portal in one action.
- **Files** — `frontend/lib/staff/registry.ts` (single source of truth: accents, icons, roles, grouped nav trees), `frontend/components/staff/shell/*` (`StaffShell`, `StaffSidebar`, `StaffTopbar`, `StaffMobileDrawer`, `CommandPalette`), `frontend/components/staff/kit.tsx` (`StaffPageHeader`, `StatCard`, `StatusPill`, `EmptyState`), route-group layouts under `frontend/app/(admin|doctor|employee|frontdesk|lab|blood-bank|command-centre)`. i18n: `staffShell` namespace in `en.ts` + `hi.ts`.
- **Usage** — Sign in at `/staff-login`; press `Ctrl/⌘+K` anywhere in a staff portal to jump.
- **Status** — Complete. Guards and role lists are unchanged — the shell is presentation-only. Superseded chrome removed (`PortalLogoBar`, `DoctorSidebar`, `DoctorHeader`).
- **Limitations** — Portal pages keep their existing in-page markup; migrate them to the `kit.tsx` primitives incrementally.

---

### 1.28 Feedback ecosystem (Phases 0–5)
- **What** — One shared, event-driven feedback engine across all four populations (design: [`feedback-ecosystem-design.md`](./feedback-ecosystem-design.md)). **Patients**: clinical completions (OPD queue complete / queue-board DONE / IPD discharge finalize) auto-issue journey-assembled surveys — module tags (`emergency_admission`/`icu`/`ot`/`wait_time`) computed from the real episode pick which questions render — answered in a one-tap tokenised wizard (`/feedback/[token]`: emoji likert, colour-graded NPS, adaptive drill-downs after a low score, DPDP consent capture, bilingual, no login); detractors (NPS ≤ 6, ≤ 2/5, or a "no") auto-open a grievance service-recovery ticket in the same transaction, and resolving it sends the patient a "you said, we did" notification. A survey-fatigue governor caps patients at one survey per window (IPD instrument bypasses + supersedes). **Employees**: provider→consumer service-graph edges cycle department scorecards; a `pulse_cycle` rule runs the engagement pulse + eNPS; all employee aggregates are k-anonymous in the query layer (`FEEDBACK_K_MIN`); identified high-five recognition feed on ESS. **360 reviews** ride the appraisal machinery: nominate → approve (auto-adds cross-department raters from the graph) → collect, with per-relation anonymity floors (peer/cross-dept n≥3, upward n≥5) and an **HITL AI synthesis** (pending until a human accepts). **Doctors**: ops-flags (urgent/patient-safety → immediate work item) in, monthly digest (NPS vs specialty + mandatory case-mix caveat, no verbatims) out. **Leadership**: `/analytics/experience` XM centre — KPI tiles, engagement×experience department matrix, negative themes, closed-loop recovery queue with 72 h SLA flags — fed additionally by idempotent implicit-signal ingestion (grievances + negative Aria voice sentiment).
- **Files** — Backend: `models/feedback.py` (12 tables, migrations `0077`–`0079`), `routers/feedback.py` (5 routers), services `feedback_{admin,360,xm}_service` + `feedback_service`, job `tasks/feedback_lifecycle.py`, hooks in `doctor_queue_service`/`doctor_portal`/`ipd_admissions`/`grievance`. Frontend: `(public)/feedback/[token]`, `(admin)/admin/feedback` (7-tab builder), `(admin)/analytics/experience`, cards `components/{patient/FeedbackInviteCard,employee/EssFeedbackCards,doctor/DoctorFeedbackCards}.tsx`, 8 `feedback*Api` blocks, MSW `mocks/handlers/feedback.ts`, i18n namespaces `feedbackAdmin`/`feedbackSurvey`/`xm` + portal/employee/doctor sub-namespaces (en + hi). Tests: `test_feedback_{foundation,phase1..phase5}.py` (40).
- **Usage** — Author instruments at `/admin/feedback` (publish enforces en+hi parity); complete a consultation or discharge to trigger; patients answer from the dashboard banner or link; ESS shows pending surveys + recognition + My 360; leadership reads `/analytics/experience`.
- **Status** — All six planned phases complete (PRs #111, #114–#118). Migrations `0077`–`0079` verified on SQLite only — run against Postgres 16 before production deploy.
- **Limitations** — WhatsApp survey delivery awaits an approved WABA template (the wizard is already the landing page); housekeeping 1-tap micro-rating needs a ward→shift-lead mapping; doctor↔doctor referral feedback waits for the Referral Management portal.

---

## 8. Delivery Summary / Changelog

Organised by milestone. Each line names the feature, files of record,
and the migration (if any) that landed it.

### Next.js 16 + React 19 upgrade (Jul 31 2026)

- ✅ Framework upgraded **Next 14.2.4 → 16.2.12**, **React 18.3.1 → 19.2.8** (React 19 is a Next 16 requirement); `@types/react`@19, `eslint`@9, `eslint-config-next`@16, `lucide-react` 0.395 → 0.577 (old peer range capped at React 18) — `frontend/package.json`
- ✅ **Turbopack is now the default bundler** for `next dev` and `next build`; `output: "standalone"` verified working — toolchain notes + traps in `frontend/ARCHITECTURE.md §15`
- ✅ `next lint` removed in Next 16 → migrated to the ESLint CLI with flat config; `.eslintrc.json` deleted, `eslint.config.mjs` added — `frontend/eslint.config.mjs`
- ✅ Fixed 4 real breaking changes: Google Fonts `@import` hoisted above the `@tailwind` directives (Turbopack rejects a mid-file `@import`; the shipped CSS was previously invalid, so the Devanagari webfont never applied), duplicate root-route stub `app/(public)/page.tsx` deleted, `data-scroll-behavior="smooth"` added to `<html>` to preserve scroll-to-top on navigation, and a React 19 `RefObject<T | null>` widening in `app/(public)/home/page.tsx`
- ✅ Node floor raised to ≥ 20.9 — `frontend/Dockerfile` and both CI jobs pinned to Node 22 (`.github/workflows/ci.yml`)
- Verified against a captured Next 14 baseline: 156 routes build, typecheck 27 → **22** errors with **zero regressions**, lint errors unchanged at 20, Jest 2/2; dev server + `/home`, `/doctors`, `/doctors/1` and the Hindi toggle smoke-tested in-browser. Remaining blockers tracked in `docs/known_issues.md §7.7–7.8`.

### Feedback ecosystem — Phases 0–5 (Jul 17–18 2026)

- ✅ Strategy + architecture design doc — `docs/feedback-ecosystem-design.md` (PR #109/#111)
- ✅ P0 foundation: 8-table engine schema, bilingual question bank, i18n-parity publish gate, data-driven trigger rules, tokenised invitations, lifecycle sweep, `/admin/feedback` builder — `models/feedback.py`, `routers/feedback.py`, migration `0077` (PR #111)
- ✅ P1 patient loop: clinical completion hooks, one-tap survey wizard `/feedback/[token]`, dashboard banner, detractor → grievance recovery — PR #114
- ✅ P2 journey intelligence: episode-derived module assembly, adaptive drill-downs, patient fatigue governor (`FEEDBACK_GLOBAL_CAP_DAYS`), discharge trigger, "you said, we did" notification — PR #115
- ✅ P3 employee side: service-relationship graph + scorecard cycles, pulse + eNPS, k-anonymity query layer (`FEEDBACK_K_MIN`), recognition feed, ESS cards — migration `0078` (PR #116)
- ✅ P4 individual subjects: 360 slates w/ graph auto-raters + anonymity floors + HITL AI synthesis; doctor ops-flags + monthly digest — migration `0079` (PR #117)
- ✅ P5 leadership XM centre `/analytics/experience` + implicit-signal ingestion (grievances, negative voice sentiment) — PR #118
- Tests: 40 across `test_feedback_{foundation,phase1..phase5}.py`; index `docs/domains/feedback.md`

### Operations Command Centre MVP redesign (Jul 17 2026)

- ✅ `/operations` rebuilt as a multi-page command centre — network band, KPI band, census/occupancy trend charts, flow funnel, dept heat, IPD capacity, service-line + finance tiles — `frontend/app/(admin)/operations/page.tsx`, shared pieces `frontend/components/operations/*`
- ✅ `/operations/alerts` Alert Action Centre — lifecycle (new→acknowledged→resolved), assignment, severity filters, resolved history, HITL-gated AI recommendations (accept/dismiss before anything applies) — `operations/alerts/page.tsx`, `components/operations/alert-cards.tsx`
- ✅ `/operations/flow` — ward bed board, evening capacity forecast, ED snapshot + triage mix, OT utilisation — `operations/flow/page.tsx`
- ✅ New combined `GET /api/operations/dashboard` (frontend wire shape + cross-facility network band) fixing the metrics contract mismatch — `backend/app/{routers,services,schemas}/operations*.py`, tests in `tests/test_operations.py` (10/10)
- ✅ Cohesive synthetic demo dataset (three facilities, internally consistent) + in-memory alert mutations — `frontend/mocks/handlers/operations.ts`; sidebar gains Alert Centre + Capacity & Flow (`lib/staff/registry.ts`); ~120 new `t.operations.*` strings en+hi. PR #110.

### Staff portals redesign — unified StaffShell (Jul 02 2026)

- ✅ One config-driven shell for every staff portal — dark grouped-nav rail (accent glow, active-page bar, collapse-to-icons) + glass topbar (breadcrumb · global search · live clock · language toggle · context/bell slots · profile dropdown) + full-nav mobile drawer — `frontend/components/staff/shell/*`, driven by the new portal registry `frontend/lib/staff/registry.ts` (accents, icons, roles, nav trees — single source for sidebar, breadcrumbs, drawer, palette, hub)
- ✅ Ctrl/⌘+K command palette — role-filtered one-action jump to any page in any permitted portal — `components/staff/shell/CommandPalette.tsx`
- ✅ Path-aware `(admin)` chrome: Pharmacy / Billing / HR / Inventory gain persistent grouped sidebars; `/pharmacy/counter-display` now renders chrome-free (TV board) — `app/(admin)/layout.tsx`
- ✅ Staff hub redesigned as registry-driven mission control (time-aware greeting, palette search entry, domain-grouped role-aware tiles, locked-portal strip; new Aria Command Centre + AI Analytics tiles) — `app/(admin)/staff-portal/page.tsx`
- ✅ Staff page kit for incremental adoption — `StaffPageHeader` / `StatCard` / severity-tiered `StatusPill` / `EmptyState` — `components/staff/kit.tsx`
- ✅ New `staffShell` i18n namespace + 2 hub cards (en+hi parity); `StaffUserMenu` gains amber/orange/indigo/pink/sky accents; superseded chrome removed (`PortalLogoBar`, `DoctorSidebar`, `DoctorHeader`) — guards and role lists unchanged (presentation-only)

### Aria-Voice telephony + Command Centre — Phases 1–3 (Jun 26 2026)

The standalone Sarvam/Exotel voice agent integrated as a Pipecat sidecar
(`voice/`) with call persistence, a Command Centre dashboard, and an
offline-first post-call analytics pipeline. Sovereign (voice path Sarvam-only;
analytics on-device, never OpenAI — DPDP). Design `backend/ARCHITECTURE.md §16`
+ `frontend/ARCHITECTURE.md §11.9`; schema `docs/database_schema.md §3.15`;
API `docs/api_reference.md §2.22`; features `docs/features_delivered.md §1.26`.

- **P1 (0063)** — voicebot → portal integration: sidecar reports lifecycle +
  transcript + health; `voice_calls`/`_turns`/`_analytics`/`_agent_health`;
  `/api/voice` ingest (shared-secret, idempotent on `call_sid`) + role-gated
  reads + SSE; new role `command_centre`; DPDP caller masking + salted hash +
  consent. PR #86.
- **P2** — Command Centre dashboard `(command-centre)/command-centre`: Live
  Call Monitor (SSE), Call History + drill-down, Analytics Overview, Agent
  Health. `voiceApi` + `useVoice` hooks; bilingual en/hi. PR #87.
- **P3** — post-call analytics: intent/sentiment/entities/resolution/flags +
  summary; rule-based + optional on-device Ollama; immediate on call-end +
  `voice_analytics_drain` sweeper; idempotent. PR #88.
- 12 e2e tests (`backend/tests/test_voice{,_analytics}.py`); full en/hi i18n
  parity; Sarvam-only voice path; auto-persisted analytics (no HITL — telemetry,
  not a patient mutation). Follow-ups: per-turn latency capture, staff-portal
  nav card, live-call validation (`voice/README.md`).

### Inventory portal — Phases 1–6 (Jun 18–20 2026)

General (non-drug) supply chain; drug stock stays in Pharmacy. One model
module + 7 services + route group `(admin)/inventory`; migrations `0054–0059`.
Design `backend/ARCHITECTURE.md §15` · `frontend/ARCHITECTURE.md §11.8`;
schema `docs/database_schema.md §3.14`; API `docs/api_reference.md §2.21`;
features `docs/features_delivered.md §1.25`.

- **P1 (0054)** — item/SKU master, store hierarchy, batch stock (single-source on-hand), dashboard + at-risk zone. New roles `store_keeper`/`procurement_officer`. PR #63.
- **P2 (0055)** — vendor master, goods receipt (GRN), GS1 scan-to-fill. PR #64.
- **P3 (0056)** — indents → FEFO inter-store transfers + cycle counting (SoD). PR #65.
- **P4 (0057)** — reorder suggestions, requisitions → POs → receive-against-PO → vendor returns (SoD). PR #66.
- **P5 (0058)** — tiered expiry report, recall quarantine + batch trace, cold-chain excursion register, controlled-substance register. PR #67.
- **P6 (0059)** — analytics + CSV exports + daily at-risk digest + **AI demand-forecast (HITL)**. PR #68.
- 38 e2e tests (`backend/tests/test_inventory_*.py`); full English/Hindi i18n parity; money in paise; append-only audit on every mutation; AI gated (never auto-orders).

### Employee/HR ERP — Phase 2 (compliance depth + talent lifecycle) (Jun 17–18 2026)

The talent-lifecycle + first-AI layer over the MVP, chained end-to-end
(**onboarding creates the employee → … → exit/FnF retires it**) and feeding the
NABH A3 evidence pack. Every AI touch passes the HITL accept/reject gate (root
`CLAUDE.md` rule #2) and is reached only through `app.ai.get_llm_client`
(offline-capable). Deep design `docs/features_delivered.md §1.24` (Phase 2
table); blueprint `docs/employee-hr-erp-portal-design.md §8`.

- **Recruitment/ATS** (migration `0045`). `job_requisitions`, `candidates`;
  `recruitment_service` (AI résumé parsing, **HITL**-gated); router `recruitment`.
- **Payroll anomaly detection** (migration `0046`). `payroll_anomalies`;
  `payroll_anomaly_service` (statistical + LLM briefing); HITL acknowledge/dismiss.
- **Performance / PMS** (migration `0047`). `appraisal_cycles`, `appraisals`,
  `appraisal_goals`; `performance_service` (self→manager review, **AI summary
  HITL**); routers `performance.{hr,ess}` + `(admin)/hr/performance` +
  `(employee)/employee/performance`. Feeds NABH **`HRM.APPRAISAL`**.
- **Training / L&D** (migration `0048`). `training_courses`, `training_sessions`,
  `training_records`; `training_service` (catalogue → session → nominate →
  complete, computed expiry); routers `training.{hr,ess}` + `(admin)/hr/training`
  + `(employee)/employee/training`. Feeds NABH **`HRM.TRAINING`**.
- **Onboarding** (migration `0049`). `onboarding_cases`, `onboarding_tasks`;
  `onboarding_service` (checklist + doc-verification gate; completion **creates
  the Employee**); router `onboarding` + `(admin)/hr/onboarding`.
- **Reimbursements** (migration `0050`). `reimbursement_claims`,
  `reimbursement_items` (paise); `reimbursement_service` (ESS submit → HR
  approve/reduce/reject/pay); routers `reimbursement.{ess,hr}` + ESS/admin pages.
- **Loans / advances** (migration `0051`). `employee_loans`, `loan_repayments`
  (paise); `loan_service` (approve→flat-interest EMI→disburse schedule→repay→
  close); routers `loan.{ess,hr}` + ESS/admin pages.
- **Exit + auto-FnF** (migration `0052`). `exit_cases`, `exit_clearance_items`
  (paise); `exit_service` (clearance → FnF **auto-pulls** outstanding loans +
  approved-unpaid reimbursements → approve → pay → Employee `exited`); router
  `exit_` + `(admin)/hr/exits`.
- **Attrition prediction** (migration `0053`). `attrition_risks`;
  `attrition_service` (heuristic flight-risk scan + LLM briefing + **AI retention
  action HITL**); router `attrition` + `(admin)/hr/attrition`.
- 35+ e2e tests (`test_{performance,training,onboarding,reimbursement,loan,exit,
  attrition}.py`); i18n parity for `t.{performance,training,onboarding,
  reimbursements,loans,exits,attrition}.*`. Migrations `0045–0053` stack
  linearly on the Phase-3 head `0044`.

### Employee/HR ERP — Phase 3 (healthcare moat) (Jun 16 2026)

The differentiation layer atop the statutory-payroll MVP (S0–S4.2). Four
slices chained into one HITL-gated, audited flow no Indian HRMS bundles —
**credential → privilege → skill-mix-safe roster → on-call → CME-to-renewal →
credential-gated locum**. Deep design `backend/ARCHITECTURE.md §14`;
`docs/features_delivered.md §1.24`; blueprint `docs/employee-hr-erp-portal-design.md §9`.

- **P3.S1 Credentialing & Privileging** (migration `0041`). `clinical_privileges`,
  `credentialing_records`, `privilege_grants`; `credentialing_service`; router
  `credentialing` + ESS `(employee)/employee/credentials`. A privilege is
  granted only to a clinician holding a current verified record (HITL).
- **P3.S2 Clinical rostering + skill-mix safety** (migration `0042`).
  `staffing_requirements` + `shift_assignments.department_id`;
  `rostering_service.evaluate_safety` (safe/understaffed/**unsafe**); router
  `rostering` + `(admin)/hr/rostering`.
- **P3.S3 On-call duty + CME/CPD** (migration `0043`). `on_call_assignments`,
  `cme_records`; `oncall_service` / `cme_service`; router `duty` (oncall + cme)
  + `(admin)/hr/duty`. Renewal credit target is illustrative (verify vs council).
- **P3.S4 Locum / contract** (migration `0044`). `locum_engagements`,
  `locum_sessions` (paise); `locum_service` (activation reuses the S1 credential
  gate; per-session pay); router `locum` + `(admin)/hr/locum`.
- 19 e2e tests (`test_{credentialing,rostering,duty,locum}.py`); i18n parity
  `t.{credentialing,duty,locum,rostering}.*`. Migrations renumbered `0041–0044`
  to stack on the blood-bank head `0040` (merge linearisation).

### Blood Bank Portal — Phases 0–3b (Jun 12 2026)

Greenfield, self-contained blood-bank subsystem mirroring the Lab domain
(router→service→model, `get_optional_user` + frontend `<AdminGuard>`, two HITL
release gates, portable types, paise/audit/consent). Backend `routers/blood_bank.py`
+ services `blood_donor_service` / `blood_inventory_service` /
`blood_request_service` / `blood_analytics_service` / `blood_camp_service`;
frontend route group `(blood-bank)` + `bloodBankApi` (en/hi parity under
`t.bloodBank.*`). Detail in `backend/ARCHITECTURE.md §13` +
`docs/features_delivered.md`; tables in `docs/database_schema.md`.

- **P0–1 — registry, screening, inventory** (migration `0038`). `blood_donors` /
  `blood_donations` / `blood_donation_screenings` / `blood_units`; donors are a
  separate entity (optional `patient_id`); donation eligibility (age / weight /
  90d-male·120d-female interval); component separation with component-specific
  expiry; self-contained ABO + 5 mandatory TTI markers with **officer HITL
  release** (reactive can never release); FEFO inventory + discard. New roles
  `blood_bank_technician` / `blood_bank_officer`.
- **P2 — clinical transfusion loop** (migration `0039`). `blood_requests` /
  `blood_crossmatches` / `blood_transfusions` / `transfusion_reactions`. Reserve
  ABO/Rh-compatible stock (red-cell vs plasma vs platelet matrix) → crossmatch →
  **officer HITL** accept/reject → issue (`ChargeSource.blood_bank` charge in
  paise) → bedside start/complete → adverse-reaction (haemovigilance).
- **P3 — analytics, alerts & compliance**. Read-only analytics (collection vs
  demand, wastage, vein-to-issue TAT, retention, distributions, daily trend),
  operational alerts (low stock / expiring / recall), eRaktKosh/NABH CSV exports.
- **P3b — camps + public & patient surfaces** (migration `0040`). `blood_camps`
  + `blood_donations.camp_id`; public PII-free `/blood-availability` widget;
  caregiver-aware patient `/portal/blood` donor card + request tracking.

### Nurse Portal + IPD — Phases 0–4 (Jun 11 2026)

The in-patient bedside-execution layer on a real IPD source of truth. Backend
under `routers/{ipd_admissions,nurse_portal}.py` + services `ipd_service` /
`nurse_service` / `nurse_task_service` / `nurse_mar_service` /
`nurse_chart_service`; frontend `(admin)/nurse/page.tsx` + `nurseApi`
(en/hi parity under `t.nurse.*`). All mutations audited; the AI handover draft
is HITL-gated. Feature detail in `docs/features_delivered.md §1.17`; tables in
`docs/database_schema.md`.

- **P0 — IPD foundation** (migration `0033`). `wards` / `beds` / `admissions`
  + bed-occupancy lifecycle (admit → transfer → discharge) in `ipd_service`;
  doctor portal `/api/doctor/ipd` migrated to read these tables (in-memory
  seed kept only as a fresh-DB fallback).
- **P1 — Ward board & vitals** (migration `0034`). NEWS2-cued ward board +
  bedside vitals (`recorded_by=nurse`, °F→C); `vitals.temperature_c` + `notes`
  added; readings surface live in the doctor IPD canvas.
- **P2 — Tasks & SBAR handover** (migration `0035`). `nursing_tasks` state
  machine + `shift_handovers` (draft → submitted → acknowledged) with a HITL
  AI draft grounded in the ward census (`NURSE_HANDOVER_DRAFT_SYSTEM`).
- **P3 — Medication Administration Record** (migration `0036`).
  `medication_administrations`; frequency parser → idempotent dose schedule;
  ward-wide "meds due" round signed off behind a **5-rights** check.
- **P4 — Care plans / I-O / escalation** (migration `0037`). `care_plan_items`,
  `intake_output_events` (running balance), `clinical_escalations` (severity
  auto-graded server-side from the latest vitals).

### Employee/HR ERP — MVP (S0–S4.2) (Jun 06–08 2026)

The statutory-payroll MVP for the workforce that runs the hospitals. New roles
`employee`/`hr_manager`/`payroll_admin`; ESS portal `(employee)` (blue accent) +
HR admin under `(admin)/hr/*`. Reuses the existing audit/consent/JWT/i18n/job
plumbing. Money in integer paise; statutory PII minimised (Aadhaar/bank last-4,
PAN masked). Deep design `docs/employee-hr-erp-portal-design.md`;
`docs/features_delivered.md §1.24`.

- **S0 foundations** — roles + ESS scaffold + `get_current_{employee,hr,payroll}`
  guards + seeded staff accounts.
- **S1 Employee master** (migration `0028`). `departments`, `designations`,
  `employees` (NABH personal file), `employee_documents`, `employee_licenses`;
  clinicians link to existing `Doctor` rows. HR directory/onboard/detail + ESS
  profile.
- **S2 Attendance & Leave** (migration `0029`). `shifts`, `shift_assignments`,
  `attendance_records`, `leave_types`, `leave_balances`, `leave_requests`;
  apply→approve (deduct balance) + `leave_accrual` job.
- **S3 Payroll engine** (migration `0030`). `salary_structures`,
  `salary_components`, `payroll_runs`, `payslips`; run consumes attendance for
  LOP proration, freezes payslips, finalise gates ESS visibility.
- **S4 / S4.1 / S4.2 Statutory** (migrations `0031–0032`). Effective-dated
  table-driven `statutory_configs` (PF/ESIC/PT/LWF/TDS); regime-aware TDS +
  Form 16 + 24Q; file exports (EPFO ECR `#~#~`, ESIC CSV, 24Q Annexure-II,
  Form 16 Part-B). Rates are illustrative defaults — verify vs primary portals.
- Three healthcare-moat *teasers* shipped here (licence-expiry tracker, staff
  health, read-only roster); the full moat is **Phase 3** (above).
- PRs #22–#31. Note: the harness fix (#32) made these suites runnable —
  `test_{hr,attendance_leave,payroll,statutory,tds,statutory_export}.py`.

### Billing & Payments programme — E1–E6 (Jun 03 2026)

The financial backbone of the platform, delivered as six stacked epics on
one branch. Money is **integer paise** end-to-end; clinical/ops modules post
**charges** to a **billing account** and billing owns the **invoice**. Full
design in `docs/billing-payments-portal-design.md`; tables in
`docs/database_schema.md §3.8`; endpoints in `docs/api_reference.md §2.8`.

- **E1 — money → paise** (migration `0016`). Convert `invoices` /
  `invoice_line_items` / `payments` money columns `Float`→`Integer` paise;
  `services/billing/money.py` (`to_paise`, `apply_pct`); front-end `formatINR`.
- **E2 — tariff master** (migration `0017`). `tariffs` / `rate_plans` /
  `tariff_rates` / `payers` + an effective-dated price **resolver**;
  `routers/billing_config.py` (admin/finance) + `/billing` config screen.
  New roles `cashier` / `billing_exec` / `finance` (VARCHAR enum — no migration).
- **E3 — accrual ledger** (migration `0018`). `billing_accounts` + `charges`;
  `account_service` as the single charge/invoice writer; **front-desk
  `collect_fee` + pharmacy `_generate_invoice` rerouted** through it
  (contracts preserved); patient `/api/billing/*` reads **secured** (token +
  ownership/caregiver).
- **E4 — billing desk**. `portal_service` + `routers/billing_portal.py`:
  dashboard, accounts list/detail, **counter collection** + receipt, discounts
  (per-role ceilings), refunds, **day-close**. Pages under `(admin)/billing/*`.
- **E5 — IPD + packages** (migration `0019`). `account_type`/admit/discharge
  on accounts; **deposits/advances** (account-level payments → `payments.invoice_id`
  nullable); `packages` + `package_items`; discharge settlement.
- **E6 — insurance/TPA claims** (migration `0020`). `insurance_claims` +
  `claim_events`; `claim_service` state machine
  (eligibility→preauth→submitted→queried→approved→settled|denied) with co-pay
  and an NHCX-shaped payload; settle posts an `insurance` payment to the
  account. `(admin)/billing/claims/*` work queue + detail.
- **Seed** — self-pay rate plan + 16 tariffs + 4 packages + self-pay/TPA/
  corporate/PM-JAY payers; finance/billing/cashier demo accounts.
- **Tests** — `tests/test_billing_{money,account,portal,ipd,claims}.py`.

### M19.10 — Front Desk (Reception) Portal MVP (Jun 02 2026)

A dedicated reception portal at `/frontdesk` (route group `(frontdesk)`), gated to the new **`front_desk`** role (+ `admin`), that ties the desk into the live scheduling/billing stack end-to-end. Built phase-by-phase A→F; reception is the **authorised override** for caps/no-show/overlap. Single-hospital MVP (multi-location desk routing deferred).

**Role & foundation (Phase A).** New `UserRole.front_desk` (VARCHAR enum — **no migration**) + `get_current_front_desk` dependency (403 unless `front_desk`/`admin`). Seed account `reception@saralhealth.co.in`. Migration `0014` adds nullable `appointments.checked_in_at`. Frontend `FrontDeskGuard`, staff-login `frontdesk` portal key, staff-portal hub tile, `(frontdesk)` shell layout with i18n sidebar + header hospital selector (`FrontDeskHospitalProvider`, a route-group-scoped context — not global Zustand).

**Dashboard + Register/Search (Phase B).** `GET /api/front-desk/today` (counts: appointments / checked-in / waiting / completed / walk-ins / no-shows + expected-fee + per-doctor strip with now-serving token). `GET /patients?phone=` (roster), `GET /patients/search?q=` (ilike name/mobile), `POST /patients` (staff no-OTP registration → claimable profile). Pages: `/frontdesk` (KPI dashboard, 30s poll), `/frontdesk/patients` (search + register tabs).

**Booking & Walk-in (Phase C).** `POST /book/opd` (token) + `POST /book/slot` (Teleconsult). `is_walk_in=true` is reception's override: bypasses cap/no-show/overlap and returns `overlap_warning` instead of a 409. Added a keyword-only `is_walk_in` to `appointment_service.book_appointment` (slot path) mirroring `opd_booking_service.book_opd_token`. Page `/frontdesk/book` — 4-step flow (patient → OPD/Tele → doctor → session/slot) with walk-in toggle.

**Check-in (Phase D).** `GET /checkin` (today's board, not-arrived first) + idempotent `POST /checkin/{id}` (stamps `checked_in_at`). Page `/frontdesk/checkin` — Awaiting-arrival / Arrived board with one-click mark-arrived; feeds the dashboard `checked_in` KPI.

**Billing (Phase E).** Migration `0015` adds nullable `invoices.appointment_id` FK (idempotency + board link). `GET /billing` (board with consult-fee/payment state), `POST /billing/collect` (consult fee → **paid** `Invoice` + `InvoiceLineItem` + `Payment`, idempotent — re-collect returns the same invoice, no double charge), `GET /billing/invoice/{id}` (printable). Page `/frontdesk/billing` — To-collect / Collected board, cash/card/UPI, printable invoice overlay (`window.print()` with a scoped `@media print` stylesheet).

**Availability enquiry + docs (Phase F).** Page `/frontdesk/enquiry` — read-only doctor availability lookup (OPD sessions + Teleconsult days, next 14 days) reusing `doctorsApi` + `sessionsApi` — **no new backend**.

**Verified live (per phase, then cleaned up):** today-shape with real booking; register→201 (age from DOB) + roster/search; OPD walk-in override over a full session (token > cap) while non-walk-in→409; Teleconsult slot→201; same-patient overlap→`overlap_warning:true`; missing identity→422; check-in idempotent (same timestamp on re-call)→200, unknown→404; fee collect→paid invoice + receipt, idempotent re-collect→same invoice, bad method→400, board flips paid; public OPD/slot booking regression (send-otp→identify→book→201) — `book_appointment` change is additive. 11 `/api/front-desk/*` routes registered. i18n `t.frontDesk.*` 151/151 en↔hi parity.

Files: backend `models/{user,appointment,invoice}.py`, `dependencies.py`, `seed.py`, `alembic/versions/{0014_appointment_checkin,0015_invoice_appointment}.py`, `schemas/{front_desk,appointment}.py`, `services/{front_desk_service,appointment_service}.py`, `routers/front_desk.py`, `main.py`; frontend `app/(frontdesk)/**` (shell + 6 pages), `components/layout/{FrontDeskGuard,AdminGuard}.tsx`, `lib/frontdesk/hospital-context.tsx`, `lib/{api,store}.ts`, `app/(public)/staff-login/page.tsx`, `app/(admin)/staff-portal/page.tsx`, i18n en+hi.

**Known follow-up:** Aria OTP-verify fast-follow (guards enforced now); multi-location desk routing; insurance/multi-line invoices (billing is consult-fee-only for MVP).

### M19.9-FIX6 — Anti-fake / no-show booking controls + OTP-identity registration (Jun 02 2026)

A 6-phase hardening of the whole booking ecosystem so the hospital can't be gamed by duplicate / fake / no-show bookings, plus a proper guest-registration flow. Applies on **every** booking surface (public doctor page, patient portal, Aria); front-desk walk-ins are the sole, deliberate override.

**1 — OTP-first identity + claimable registration.** New `POST /api/appointments/identify` `{phone, otp}` verifies + consumes the OTP, marks the phone verified for `BOOKING_VERIFY_TTL` (5 min), and returns the **patient roster** for that number. The booking UI then shows a **"who is this for?" dropdown** (self + family, with ages) or, for a new number, **Name + Date-of-birth only** — which auto-creates a **claimable patient profile** the person completes later in the portal. `services/booking_identity.py` (`verify_and_roster`, `is_phone_verified`, `resolve_online_patient`). This makes the "(name + phone) identity" structural: a parent and child on one phone are distinct Patient rows, so a parent's booking never collides with the child's.

**2 — Booking guard (`services/booking_guard.py`).** A single gate every create path runs through (`assert_can_book`): **overlap** (no two active appointments with overlapping time windows on the same date, across any doctor/specialty + OPD & Teleconsult) → **no-show soft-block** (≥ `NOSHOW_BLOCK_THRESHOLD` no-shows in `NOSHOW_WINDOW_DAYS` → "please call the front desk") → **active cap** (≤ `BOOKING_ACTIVE_CAP` upcoming appointments in the next `BOOKING_WINDOW_DAYS`). Each raises a distinct domain error → **409** with a friendly message. Wired into `book_opd_token`, `book_appointment` (slot — covers `/slot` + portal + Aria), so no surface can bypass it.

**3 — Surfaces.** Public doctor page (OPD + Teleconsult) reworked to the 2-step verify→roster/new flow (`GuestBookingFields`). Patient portal `/portal/appointments/new` gained **real token-based OPD booking** (was slot-only) by reusing `OpdBookingPanel`. `/opd` + `/slot` are **caregiver-aware** (validated `X-Acting-For` → books for the dependent). Aria surfaces the guard's exact reason in-chat.

**4 — Walk-in override.** Front-desk/doctor walk-ins (`is_walk_in`) bypass the guard but return an `overlap_warning`; the Live OPD Queue shows a soft "issued anyway — overlapping appointment" toast.

**Config knobs:** `BOOKING_ACTIVE_CAP=3`, `BOOKING_WINDOW_DAYS=7`, `NOSHOW_BLOCK_THRESHOLD=3`, `NOSHOW_WINDOW_DAYS=7`, `BOOKING_VERIFY_TTL=300`.

**Verified live (consolidated):** wrong-OTP→400, verify→roster, new-patient OPD→201 (profile auto-created, age from DOB), roster reflects, same-patient overlap→409, parent/child same-window→allowed, active-cap→409 at the 4th, no-show→409 at 3/7d, Teleconsult slot→201, walk-in overlap issued with warning.

Files: `services/{booking_guard,booking_identity}.py` (new), `schemas/opd_booking.py` (identify + guest-identity shapes), `routers/appointments.py` (`/identify`, caregiver-aware `/opd` + `/slot`, guard mapping), `services/{opd_booking_service,appointment_service,aria_service}.py` (guard hooks), `services/auth_service.py` (`verify_otp_only`), `config.py`; frontend `components/doctors/GuestBookingFields.tsx` (2-step), `OpdBookingPanel.tsx`, `app/(public)/doctors/[id]/page.tsx`, `app/(portal)/portal/appointments/new/page.tsx` (OPD booking), `app/(doctor)/doctor/queue/today/page.tsx` (walk-in warning), `lib/api.ts`, i18n en+hi.

**Known follow-up:** Aria OTP-verify (guards enforced now; OTP is the agreed fast-follow). A dedicated front-desk/reception portal (walk-in override currently lives in the doctor's Live Queue) is planned as its own milestone.

### M19.9-FIX5 — Guest booking form polish + OPD/Teleconsult parity (May 31 2026)

The guest booking fields rendered cramped (name + phone + "Send code" jammed onto one row, so the mobile input showed only "10-") and the two tabs differed (OPD's "Reason for visit" vs Teleconsult's labelled "Chief complaint"). Redesigned `GuestBookingFields` into a clean bordered **"Your details"** card with stacked, labelled rows — Full name (full width), Mobile + compact Send-code button on their own row (phone no longer squeezed), and a spaced-out verification-code field with a shield icon + green check on a valid code. Both the OPD and Teleconsult tabs now render the **same** identity/OTP card in the **same position** (pick → Your details → reason → confirm) and use an identical "Reason for visit (optional)" field. Added `t.appointments.otp.yourDetails` (en+hi, 18/18 parity). Pure presentational change — no API changes.

Files: `components/doctors/GuestBookingFields.tsx`, `app/(public)/doctors/[id]/page.tsx` (guest details moved above reason; complaint field standardised), `lib/i18n/{en,hi}.ts`.

### M19.9-FIX4 — Public doctor page reflects live availability (May 31 2026)

The `/doctors/[id]` page showed a stale **Available Days** badge (Tue/Thu/Sat from the legacy `Doctor.available_days` JSON) and a stale OPD "Pick a day" picker (still offering Tue/Sat) after the doctor changed their availability to Mon/Thu/Sun in the portal. Two fixes:

**1 — `available_days` derived from rules.** `doctor_service` now computes a doctor's working weekdays from their active `doctor_availability` rules (new batched `_availability_days_for`, one query — no N+1) for both `get_doctor` (detail) and `list_doctors` (directory cards), falling back to the legacy column only for doctors with no rules yet. The badge + cards now track exactly what the doctor configures.

**2 — Orphaned OPD sessions self-heal.** Deleting/editing an availability rule previously left already-materialised future `opd_session` rows behind, so the public OPD picker kept offering dropped days. `opd_session_service._materialise_for_doctor` now has a **reconcile pass**: future, empty (`tokens_issued == 0`), SCHEDULED sessions whose `(weekday, start_time)` no longer matches any active rule/override are CLOSED (sessions with bookings are never touched). This runs on every `ensure_sessions_materialised` (public booking GET + schedule GET) and the nightly sweep, so the picker self-heals — Tue/Sat dropped off Dr. Pooja Yadav's picker immediately. `ensure_sessions_materialised` now always commits (reconcile closures don't bump the `created` counter).

**Verified live**: `GET /doctors/{id}` → `available_days = [Mon, Thu, Sun]`; `GET /doctors/{id}/sessions` → only Mon/Thu/Sun OPD sessions (Tue/Sat gone); directory list card → Mon/Thu/Sun.

Files: `services/doctor_service.py` (`_availability_days_for` + detail/list overrides), `services/opd_session_service.py` (reconcile pass + always-commit).

### M19.9-FIX3 — Public guest booking: name/phone form + OTP verification for OPD & Teleconsult (May 31 2026)

Guest booking was broken on the public doctor page: clicking "Get my token" returned a raw `{"detail":"Guest booking requires patient_name + patient_phone"}`. Two root causes + a requested enhancement:

**Root cause A — guest fields hidden by *any* token.** `OpdBookingPanel` hid the name/phone inputs whenever a JWT was present. But a **staff token** (e.g. a doctor logged in to test) has no `patient_id`, so the backend fell through to the guest path and 400'd. Fixed: the panel now treats a session as "signed-in patient" only when `role === "patient" && patientId`; staff/guests get the guest flow.

**Root cause B — Teleconsult had no guest path at all.** The Teleconsult tab showed only a "Login to book" link for unauthenticated users. Added a guest-capable slot booking endpoint + UI.

**Enhancement — OTP phone verification (requested).** Guests must now verify their mobile before any booking:
- `auth_service.verify_otp_only(mobile, otp, redis)` — verify + consume an OTP without issuing a session.
- `POST /api/appointments/opd` gained an `otp` field; for guests the router verifies it (400 if missing/invalid) before issuing the token.
- New `POST /api/appointments/slot` — guest-or-auth Teleconsult slot booking (name + phone + OTP for guests; reuses the guest-patient resolver + existing `book_appointment`). The original auth-only `POST /api/appointments` is untouched.
- Frontend: new shared `components/doctors/GuestBookingFields` (name, phone, **Send code → OTP input** with resend cooldown, dev OTP `1234`); wired into both `OpdBookingPanel` and the Teleconsult flow. Raw-JSON errors replaced with the backend's friendly `detail`. `t.appointments.otp.*` i18n (en+hi, 17/17 parity).

**Verified live**: guest OPD + Teleconsult bookings — no OTP → 400, wrong OTP → 400, `send` then OTP `1234` → 201 for both modes.

Files: `services/auth_service.py` (`verify_otp_only`), `schemas/opd_booking.py` (`otp`, `SlotGuestBookingRequest`), `routers/appointments.py` (`_verify_guest_otp`, OPD OTP gate, new `/slot`), `components/doctors/{GuestBookingFields,OpdBookingPanel}.tsx`, `app/(public)/doctors/[id]/page.tsx`, `lib/api.ts`.

### M19.9-FIX2 — Doctor schedule page: Teleconsult materialisation, split calendars, per-day KPIs, capacity floor (May 31 2026)

Four follow-on schedule-page issues raised after M19.9-FIX:

**1 — Teleconsult slots had the wrong duration / were stale.** The schedule showed 30-min seed slots spanning 09:00–16:30 that ignored the declared windows (e.g. 16:00–18:00 @15-min, 16:00–19:00 @10-min). New `services/teleconsult_slot_service.py` (the mirror of `opd_session_service`) materialises Teleconsult `Slot` rows from the `doctor_availability` rules at the **declared duration**, honours overrides, is idempotent on `(doctor, date, start_time)`, and **removes stale free slots** outside every declared window (booked/blocked slots preserved). Wired into the schedule GET (on-demand for the viewed week), the nightly `opd_materialiser` sweep, and verified: Pooja now shows Mon/Thu 8×15-min + Sun 18×10-min, correct durations.

**2 — Week View now has OPD / Teleconsult sub-calendars.** A mode toggle inside Week View; the week strip, KPIs, and day detail (`SlotGrid`) all switch to the selected mode instead of stacking both — no more confusion.

**3 — KPIs are per-day + mode-contextual (3 cards each).** `ScheduleStats` is driven by the *selected day* (not the week total) and the active mode: OPD → **Total Capacity / Booked / Available**; Teleconsult → **Total Slots / Available / Blocked**. `WeekStrip` chips also follow the active mode.

**4 — Live OPD Queue capacity can't drop below issued tokens.** The backend already 409'd; hardened the Live-Queue `−` stepper so it's disabled at the floor `max(issued, 1)` and the click is clamped, so capacity can never be reduced below the tokens patients have already taken for the day.

Files: `services/teleconsult_slot_service.py` (new), `tasks/opd_materialiser.py`, `routers/doctor_portal.py` (schedule GET materialises both modes), `components/doctor/schedule/{SlotGrid,WeekStrip,ScheduleStats}.tsx`, `app/(doctor)/doctor/schedule/page.tsx` (OPD/Tele toggle), `app/(doctor)/doctor/queue/today/page.tsx` (capacity floor), `t.doctor.schedule.*` i18n (en+hi, 94/94 parity). Teleconsult slot materialisation supersedes the follow-up flagged in M19.9-FIX.

### M19.9-FIX — Doctor schedule Week View reflects availability (May 31 2026)

**Bug** — the doctor portal's **Week View** ignored everything set in the **My Availability** editor. It read only the legacy `slots` table, so: OPD never appeared at all, the two modes weren't separated, and days added via the editor (e.g. Mon/Sun) showed "No slots configured" even though the doctor had configured them. Root cause: `doctor_service.get_my_schedule` had no link to the `doctor_availability` rules or `opd_session` materialisation introduced in P2A/P2B.

**Fix** — `get_my_schedule` is now **availability-driven + mode-separated**. Per day it resolves the doctor's recurring `doctor_availability` windows for that weekday (applying date overrides — the same source the editor writes), then overlays materialised data: each **OPD window** ← its `OpdSession` (capacity, tokens issued/completed, status; `PLANNED` when outside the materialisation horizon); each **Teleconsult window** ← its `slots` (available/booked/blocked + the slot list for inline block/unblock). Any slot not covered by a declared window is kept in an "Other slots" window so nothing — especially booked slots — disappears.

- **Schema** — new `ScheduleOpdWindow` + `ScheduleTeleWindow`; `ScheduleDay` now carries `opd_windows` + `teleconsult_windows` + per-mode day counts; `ScheduleTotals` split into OPD (capacity/booked) + Teleconsult (available/booked/blocked).
- **Frontend** — `SlotGrid` renders an **In-person (OPD)** section (window cards w/ "tokens issued / capacity" + status + capacity bar, read-only) and a **Teleconsult** section (per-window block/unblock slot grid; declared-but-unmaterialised windows show with an "opens for booking once published" hint). `WeekStrip` chips + `ScheduleStats` now show OPD + Teleconsult figures separately. `BookedListPanel` flattens booked Teleconsult slots from the nested windows. MSW mock + `t.doctor.schedule.weekView.*` i18n (en+hi, 15/15 parity) updated to match.

**Verified live** (Dr. Pooja Yadav) — every configured day (Mon/Tue/Thu/Sat/Sun) now shows its OPD window (capacity from the session) **and** its Teleconsult window, mode-separated; Wed/Fri correctly empty; Teleconsult block→unblock still works through the new nested shape.

**Known follow-up (flagged, not in this fix)** — Teleconsult *slots* are still not materialised from availability rules (only OPD sessions are), so a newly-added Teleconsult day shows its declared window but has no individually-bookable slots yet (also affects public bookability). Completing Teleconsult materialisation — the mirror of `opd_session_service` — is the clean next step.


### M1 — Public site + auth foundations
- ✅ Specialties / hospitals / doctors / appointments public pages — `frontend/app/(public)/*`
- ✅ Patient OTP login + JWT refresh — `routers/auth.py`, `services/auth_service.py`
- ✅ Staff (doctor / admin / pharmacist / nurse) credential login — `routers/auth.py`
- ✅ Initial schema — migration 0001

### M2 — Patient portal core
- ✅ Dashboard + vitals + medications + appointments + records — `frontend/app/(portal)/portal/*`, `routers/patients.py`
- ✅ Patient lifecycle tables (encounters, lab reports, prescriptions, fulfilment, invoices, payments, notifications) — migration 0002

### M3 — Doctor's portal
- ✅ Queue / canvas / SOAP / prescriptions / IPD / schedule — `routers/doctor_portal.py`, `frontend/app/(doctor)/doctor/*`
- ✅ AI streaming + HITL gates (patient brief, SOAP, drug interactions, discharge summary) — `routers/doctor_portal.py` + `components/doctor/notes/AIOutputReview` + `components/doctor/ai/AICopilotSidebar`
- ✅ 29 clinical templates across 17 specialties — `routers/doctor_portal.py:/templates`
- ✅ Notification bell with polling — `components/doctor/shell/NotificationBell.tsx`

### M4 — Hospital operations + Search
- ✅ Operations dashboard — `routers/operations.py`, `frontend/app/(admin)/operations/page.tsx`
- ✅ Meilisearch doctor search — `services/search_service.py`
- ✅ APScheduler metric jitter — `tasks/metrics_jitter.py`

### M5 — Patient-lifecycle modules (May 2026)
- ✅ Lab reports (with AI summary + trending) — `routers/lab_reports.py`, `services/lab_report_service.py`
- ✅ Prescriptions + refills + pharmacy portal — `routers/prescriptions.py`, `routers/pharmacy.py`, `frontend/app/(admin)/pharmacy/page.tsx`
- ✅ Billing + payments — `routers/billing.py`
- ✅ Notifications — `routers/notifications.py`

### M6 — Aria chatbot rebuild (May 2026)
- ✅ LangGraph + OpenAI BM25 RAG — `backend/app/aria/*`, `routers/aria.py`
- ✅ Voice (Whisper STT + TTS) — `aria/tts.py` + `useAriaVoice.ts`
- ✅ DPDP consent gating + in-chat booking — `components/aria/*`

### M7 — Doctor data backbone
- ✅ Migration 0005 `doctor_registration_number` (NMC reg number)
- ✅ Bulk CSV import — `backend/scripts/import_doctors_csv.py`
- ✅ Frontend exposure of reg number on profile cards

### M8 — Address + DPDP consent (May 2026)
- ✅ 7 address columns + 3 consent flags + policy version — migration 0007 + 0008
- ✅ Registration wizard + profile editor — `frontend/app/(portal)/portal/{register,profile}/page.tsx`
- ✅ AI summary persistence — migration 0006 + `patient_service.update_profile`

### M9 — Patient AI health-score pipeline
- ✅ LangGraph `gather → score → summarise` — `app/ai/health_insights/*`
- ✅ Dashboard regenerate button — `frontend/app/(portal)/portal/page.tsx`

### M10 — Caregiver subsystem (May 25-26 2026)
- ✅ 4 caregiver tables + 9 permission flags — migration 0009 + `models/caregiver.py`
- ✅ Service + OTP cache + audit + permission helper — `services/caregiver_service.py`
- ✅ 9 caregiver endpoints — `routers/caregivers.py`
- ✅ `ProfileSwitcher` + `ManagingBanner` — `components/caregiver/*`, `components/patient/shell/PatientShell.tsx`
- ✅ 4-step Add Dependent wizard + profile page — `frontend/app/(portal)/portal/caregiver/dependents/*`
- ✅ X-Acting-For wiring end-to-end — `dependencies.get_active_patient_id`, `lib/api.ts` auto-header
- ✅ React Query cache slot-per-context — every `["portal", *, acting ?? "self"]`
- ✅ Data-leak hotfix + nullable `patients.user_id` — migration 0010 + `auth_service` oldest-Patient-wins + `caregiver_service.add_dependent` never reuses caregiver User

### M11 — Documentation refresh (May 26 2026)
- ✅ `Architecture.md` extended to 28 sections (added §20 public site, §21 operations, §22 compliance middleware, §23 grievance, §24 search, §25 health insights, §26 background jobs, §27 health probes, §28 testing)
- ✅ `README.md` rewritten to match real stack + caregiver coverage + real OTP flow
- ✅ `CODE_DOCUMENTATION_REPORT.md` regenerated as the deliverables / API / config / scripts / tests / TODO reference (this file)

### M12 — Docker Compose & SQLite Hotfix (May 26 2026)
- ✅ Auto-migrate SQLite on container startup — `backend/Dockerfile`
- ✅ Docker Compose internal API proxy routing fix — `docker-compose.yml`
- ✅ Recreate and seed missing local SQLite database file — `backend/Saral.db`
- ✅ Fix and execute Shivani Khanna seeding script — `backend/scripts/seed_shivani_demo.py`
- ✅ Wiped dummy doctors, imported 245 real doctors, and synced to Meilisearch — `backend/scripts/import_doctors_csv.py`

### M13 — Aria UX rebuild (May 28 2026)
- ✅ Always-on voice dictation (TTS) with header mute toggle + active-pulse indicator — `components/aria/{AriaChat,useAriaChat}.tsx`, `aria_response.voice_response: bool = True` default
- ⚠️ **Reverted in M18** — the public "Book Appointment" CTA wiring through Aria (`ariaInitialAction` slice + `openAriaWithBooking`) was rolled back. Aria is a separate service from the formal booking flow; routing the booking CTAs through Aria conflated two different DPDP consents. The CTAs now go to the doctor profile slot picker, and Aria's consent stays scoped to Aria. See M18 for the rollback.
- ✅ Knowledge base rewrite — 25 project-grounded chunks (patient portal, caregiver, vitals, prescriptions, billing, AI insights, DPDP, off-scope examples); removed all real-hospital marketing copy — `backend/knowledge_base/regency_knowledge.md`
- ✅ Intent classifier hardening — label glossary in `INTENT_PROMPT`, softer `ARIA_SYSTEM`, `_keyword_intent_fallback` defaults to `regency_info` not `off_scope` — `app/aria/{prompts,nodes}.py`
- ✅ FEFO race-condition fix — `_resolve_drug_for_item` uses `scalars().first()` with `ORDER BY name_en ASC LIMIT 1` (multiple brands per generic no longer raise `MultipleResultsFound`)

### M14 — Pharmacy MVP B1–B4 (May 29 2026, migration 0011)
- ✅ **B1 — Data backbone**: 7 new tables + 15 columns on `prescription_fulfillments` + `patient_flags` JSON on `patients`. `senior_pharmacist` + `inventory_manager` UserRole values. — `models/{drug,inventory,pharmacy}.py`, `alembic/versions/0011_pharmacy_mvp_tables.py`, `seed_pharmacy.py`
- ✅ **B2 — Queue, FEFO dispensing, auto-invoice, auto-token, patient tracking**: 3-lane priority queue with deterministic scoring, batch-reservation/consume state machine, GST-aware invoice generator, load-balanced counter allocation, 5-step patient timeline. — `services/pharmacy_service.py`, `routers/pharmacy.py`, `components/pharmacy/LaneQueueBoard.tsx`, `(admin)/pharmacy/{page,dispense/[id]/page}.tsx`, `(portal)/portal/pharmacy-orders/[id]/page.tsx`
- ✅ **B3 — Validation pipeline + emergency fast-track**: 6-check pipeline (schema / drug-master / safe-quantity / duplicate / interaction / patient profile), `POST /orders/emergency` (P1 priority_score=99999 + 300-s SLA), WebAudio two-tone emergency beep, SLA countdown timer. — `services/pharmacy_validation.py`, `components/pharmacy/{ValidationFindings,EmergencyOrderModal}.tsx`
- ✅ **B4 — Inventory + substitution + counter display + audit**: KPI dashboard, alert feed with one-click Raise PR, drug substitution suggester with bioequivalence/doctor-approval routing, public TV display (no auth, 3-s polling, flash-on-change), paginated audit-log viewer with filter bar. — `components/pharmacy/SubstitutionPanel.tsx`, `(admin)/pharmacy/{counter-display,audit}/page.tsx`, `(admin)/pharmacy/page.tsx#InventoryDashboard`
- ✅ Full English + Hindi i18n parity under `pharmacyMvp.*` (lanes / dispense / tracking / validation / emergency / inventory / substitution / counterDisplay / audit) — `lib/i18n/{en,hi}.ts`
- ✅ `get_optional_user` dependency added — returns `CurrentUser | None` so pharmacy endpoints work with or without a token while still attributing audit rows when authenticated — `app/dependencies.py`

### M19.9-P2E — Dual-mode scheduling: analytics recompute loop (May 31 2026)

**Phase 2E — the final phase of the dual-mode scheduling roadmap** (`docs/dual-mode-scheduling-design.md`). Closes the predictive loop: the OPD ETA engine now learns each doctor's *actual* pace instead of leaning on the cold-start guess. With this, P2A→P2E are all delivered.

**Service** (services count 23 → 24) — `services/doctor_analytics_service.py`:
- `recompute_for_doctor(doctor_id, db)` — rolling average over the doctor's **last `settings.ETA_ROLLING_WINDOW` (50) completed consultations**: `mean(actual_end_time − actual_start_time)`. Durations are computed **in Python** (not SQL `EXTRACT(EPOCH …)`, which is Postgres-only and breaks the SQLite test DB — portable-types rule). Upserts the `doctor_analytics` row (`avg_consultation_minutes`, `sample_size`, `last_recomputed_at`); does not commit (the caller owns the transaction). Clamped to 0.5–999.99 min so a freak/zero-length row can't overflow `Numeric(5,2)` or zero out ETAs.
- **No-show exclusion** is automatic — the query filters `status == completed`, so a skipped (`no_show`) token never enters the window.
- **Cold-start gate stays in one place**: this service persists the raw rolling figure + sample count; the *effective* average (default 10 min until `sample_size ≥ ETA_MIN_SAMPLES` = 5) is applied by the reader `opd_booking_service._avg_consultation_minutes`, so the rule can't drift between writer and reader.

**Wiring** — `doctor_queue_service.complete_current` now: marks the token complete → `flush` → `recompute_for_doctor` (the just-finished consultation is included) → reads the effective average → drives the downstream ETA recompute + the `token_completed` event's `new_avg`. Runs synchronously in-request (one windowed query + one upsert, sub-50 ms — design §5). `skip_current` deliberately does **not** recompute (a no-show isn't a consultation).

**Verified live** (deterministic recompute test + route integration):
| Check | Result |
|---|---|
| Cold start (0 completions) | `sample_size=0`, effective avg **10.0** |
| 3 samples (8/10/12 min) | raw avg **10.0**, effective **10.0** (gated, sample < 5) |
| 6 samples | raw avg **15.0**, effective **15.0** (gate lifted at ≥ 5) |
| +1 no-show (90 min) | `sample_size` stays **6**, avg **15.0** — no-show excluded |
| Route path: book → call-next → complete | `sample_size` 0→**1**, `last_recomputed_at` set, effective avg still 10.0 (cold-start) — the recompute fires from `complete_current` |

**Roadmap complete** — M19.9-P2A (availability) → P2B (token booking) → P2C (queue orchestrator) → P2D (SSE tracker) → P2E (analytics) all shipped. Dual-mode scheduling (OPD predictive token queue + Teleconsult fixed slots) is end-to-end.

### M19.9-P2D — Dual-mode scheduling: SSE live tracker (May 31 2026)

**Phase 2D of the dual-mode scheduling roadmap** (`docs/dual-mode-scheduling-design.md`). Closes the loop between the doctor's queue (P2C) and the waiting patient: when the doctor calls/completes/skips a token, every patient watching their tracker sees their position + ETA update within a second. Analytics avg-recompute (P2E) is the last phase.

**In-process pub/sub** — `services/queue_events.py`: a tiny async broker keyed by `session_id` (`publish` / `publish_many` / `subscribe` async generator over bounded per-subscriber `asyncio.Queue`s). FastAPI-free, single-worker (the design caps subscribers per session at `max_capacity` ≈ 50); a Redis-backed pub/sub can replace it behind the same two call sites later. Slow subscribers drop overflow events rather than back-pressuring the doctor's request.

**Event wiring** — `doctor_queue_service` now publishes after each commit: `call_next` → `session_started` (first call) + `token_called` + `eta_recomputed`×waiting; `complete_current` → `token_completed` (with `duration_minutes` + `new_avg`) + `eta_recomputed`×waiting; `skip_current` → `token_skipped` + `eta_recomputed`×waiting; `add_walk_in` → `eta_recomputed`×waiting. `_recompute_etas` now returns the per-token events and accepts an optional anchor override.

**Tracker snapshot** — `services/opd_tracker_service.get_tracker_snapshot` + `GET /api/appointments/{id}/tracker` (`get_optional_user`, public-or-auth like OPD booking): `{is_opd, token_number, current_serving_token, position_in_queue, estimated_visit_time, eta_minutes_remaining, session_status, …}`. Non-OPD appointments return `is_opd=false`.

**SSE stream** — `routers/sessions.py` `GET /api/sessions/{id}/stream` (new router, mounted in `main.py`): `text/event-stream`, subscribes to the broker, 20 s `: keepalive` comments, clean teardown on disconnect. Events carry **no PII** (token numbers + times + averages) → no auth needed, so the browser's native `EventSource` consumes it directly.

**Keepalive recompute** — `tasks/queue_keepalive.py` registers a 5-min APScheduler job calling `doctor_queue_service.keepalive_recompute_active`: re-anchors waiting ETAs for ACTIVE sessions whose earliest waiting token has slipped into the past (doctor running late), then publishes the shift. On-time sessions are skipped (silent + cheap).

**Frontend** — `lib/api.ts`: `appointmentsApi.tracker` + `sessionsApi.streamUrl` + `TrackerSnapshot` / `QueueStreamEvent` types. New `/portal/appointments/[id]` tracker page: big "your token #" vs "now serving #", patients-ahead, estimated time + minutes remaining + suggested arrival window, status banner (waiting / your-turn / completed / no-show / cancelled). Loads the one-shot snapshot, then attaches a native `EventSource` to the session stream — **each event triggers a snapshot refetch** (snapshot stays source of truth; SSE is the "something changed" signal), with a 30 s backstop poll. The appointments-list token strip now links to the tracker for `waiting`/`in_consultation` tokens. Full `t.appointments.tracker.*` i18n in en + hi (18/18 parity).

**Smoke-tested live** (Dr. Pooja Yadav, Sat OPD session):
| Action | Result |
|---|---|
| Open `GET /sessions/{id}/stream` | `: connected` preamble received |
| call-next | `session_started` + `token_called` + `eta_recomputed` pushed |
| complete | `token_completed` (duration, new_avg 10.0) + re-anchored `eta_recomputed` |
| call-next #2 | `token_called` token 2 |
| `GET /appointments/{id}/tracker` | correct token / serving / position / ETA snapshot |
| startup | `queue_keepalive_registered` + `opd_materialiser_registered` |

**Known follow-ups** — the broker is single-worker (documented); a Redis pub/sub swap lands when we scale to multiple workers. **P2E (analytics recompute loop) is the final PR.**

### M19.9-P2C — Dual-mode scheduling: doctor queue orchestrator (May 30 2026)

**Phase 2C of the dual-mode scheduling roadmap** (`docs/dual-mode-scheduling-design.md`). The doctor-facing twin of P2B: where P2B *issues* OPD tokens, P2C *consumes* them — the live token board the doctor works through on `/doctor/queue/today`. Live SSE push to patient trackers (P2D) and the analytics avg-recompute hook (P2E) follow.

**Service** (services count 20 → 21) — `services/doctor_queue_service.py` drives the state machine:
- `get_today_queue` — picks the doctor's working session today (ACTIVE first, else earliest open) + the live queue (now-serving + waiting sorted by token) + counters.
- `call_next` — pulls the lowest waiting token into consultation; flips the session SCHEDULED → ACTIVE + stamps `session_started_at` on the first call; rejects (409) if a patient is already in the room.
- `complete_current` — stamps `actual_end_time`, bumps `tokens_completed`, clears the serving pointer.
- `skip_current` — marks the in-consultation token `no_show` (does **not** count toward the rolling average).
- `add_walk_in` — delegates to `opd_booking_service.book_opd_token(is_walk_in=True)` — the **only** path allowed to exceed `max_capacity` (a conscious front-desk override); re-anchors its ETA on the live clock when the session is already ACTIVE.
- `update_capacity` — raises/lowers the live cap; **lowering below `tokens_issued` is rejected (409)** — issued tokens are never revoked (the doctor-capacity invariant).
- `_recompute_etas` — after every transition, refreshes `estimated_visit_time` on waiting tokens anchored on the live clock (`session_started_at` + positions-ahead × avg). O(N) over <~50 tokens, in-request.

**Routes** — 6 new under `/api/doctor/me/queue/*` (`get_current_doctor`-gated, transport-only) in `doctor_portal.py`: `GET today`, `POST call-next`, `POST complete`, `POST skip`, `POST walk-in`, `PATCH session/{id}/capacity`. The legacy demo `/queue` board is left untouched.

**Frontend** — `lib/api.ts` `doctorQueueApi` block + `QueueTodayResponse`/`QueueTokenEntry`/`WalkInRequest`/`WalkInResponse` types. New `/doctor/queue/today` page: session header with a **+/− capacity stepper** + "X issued / Y cap" + "N completed" + "+N walk-in beyond cap" badges, a **Now-serving** panel (Call Next / Complete / Skip + "Write prescription" link to the existing flow), and a waiting list with live ETAs. Walk-in dialog issues an over-cap token. Every mutation seeds the cache from the returned snapshot; 20 s poll picks up new online bookings. New `queueToday` sidebar entry (legacy `/queue` made exact-match so both don't highlight). Full `t.doctor.queueToday.*` i18n in en + hi.

**Smoke-tested live** (Dr. Pooja Yadav, Sat OPD session):
| Action | Result |
|---|---|
| 3 guest tokens booked, `GET /me/queue/today` | session SCHEDULED, 3 waiting, avg 10 min |
| call-next | token 1 → in_consultation, session **SCHEDULED → ACTIVE** |
| call-next again (no complete) | **409** "complete or skip first" |
| complete | token 1 completed, `tokens_completed 0→1` |
| call-next + skip | token 2 → no_show, dropped from queue, completed stays 1 |
| walk-in (ACTIVE session) | token appended, ETA re-anchored to live clock |
| capacity → below issued | **409** "can't drop below issued" |
| capacity raise | 200 |

**Known follow-ups** — "Write prescription" links to the existing prescription page rather than embedding the writer modal inline (deliberate scope cut; modal-embed is a P2C+ tweak). A "pause / running-late" button + the 5-min keepalive recompute land with P2D. **P2D (SSE live tracker) is the next PR.**

### M19.9-P2B — Dual-mode scheduling: OPD token booking (May 30 2026)

**Phase 2B of the dual-mode scheduling roadmap** (`docs/dual-mode-scheduling-design.md`). Builds the patient-facing OPD token-booking loop on top of P2A's availability foundation. Queue orchestrator (P2C), live tracker (P2D), and analytics recompute (P2E) follow.

**Services** (services count 18 → 20)
- `services/opd_booking_service.py` — `list_doctor_sessions` (OPD sessions + per-day Teleconsult slot counts across a window) and `book_opd_token`: atomic token issuance under `SELECT … FOR UPDATE` on the `opd_session` row → **capacity guard (doctor's `max_capacity` = bookable tokens; over-capacity online booking → `PermissionError` → 409 "session full")** → creates the `Appointment` with `token_number` + `estimated_visit_time`, status `waiting`. ETA = `session_start + (token − 1) × avg_consultation_minutes`, where the average comes from `doctor_analytics` once `sample_size ≥ ETA_MIN_SAMPLES` (5), else the `ETA_DEFAULT_MINUTES` (10) cold-start default. Guest find-or-create mirrors `aria_service` (oldest-Patient-wins by phone).
- `services/opd_session_service.py` — `ensure_sessions_materialised` (on-demand top-up for one doctor; called by `GET /sessions` so a freshly-configured doctor isn't empty) + `materialise_all` (nightly sweep). Reads OPD availability rules, applies `CANCEL_ALL` / `ADD_WINDOW` overrides, idempotent on `(doctor, date, start_time)`.

**Background job** — `tasks/opd_materialiser.py:register_opd_materialiser(scheduler)` adds a daily APScheduler cron (02:00) + a once-at-startup run, wired onto the shared scheduler in `main.py` after `start_scheduler()`. Verified at boot: `opd_materialiser_registered` → `opd_sessions_materialised created=0 doctors=245`.

**Routes**
- `GET /api/doctors/{id}/sessions?from=&to=` — public; calls `ensure_sessions_materialised` then `list_doctor_sessions`.
- `POST /api/appointments/opd` — `get_optional_user` (guest or authenticated); books self-or-guest; `PermissionError` → **409**, missing guest name/phone → **400**.
- `_appt_to_dict` + `AppointmentSummary` now carry `token_number` / `estimated_visit_time` / `is_walk_in`.

**Config** — `ETA_ROLLING_WINDOW=50`, `ETA_MIN_SAMPLES=5`, `ETA_DEFAULT_MINUTES=10.0`, `OPD_SESSION_WINDOW_DAYS=14`.

**Frontend** — `lib/api.ts`: `sessionsApi.forDoctor` + `appointmentsApi.bookOpdToken` + OPD types; `AppointmentSummary` extended with token/ETA fields + `waiting`/`in_consultation` statuses. New `components/doctors/OpdBookingPanel.tsx` — day-chip picker ("N of M tokens left", full days disabled) → guest name/phone (hidden when signed in) → token confirmation card (big token # + estimated time + **arrival window** ETA ± 15 min + avg-time note). `/doctors/[id]` booking section now has **In-person (OPD) / Teleconsult** tabs (OPD = `OpdBookingPanel`, Teleconsult = existing slot picker; old inline appointment-type toggle removed). `/portal/appointments` shows a token + estimated-time strip, treats `waiting`/`in_consultation` as upcoming, and allows cancelling `waiting` tokens. Full `t.appointments.opd.*` i18n in en + hi.

**Smoke-tested live** (Dr. Pooja Yadav):
| Action | Result |
|---|---|
| `GET /doctors/{id}/sessions` | 7 OPD sessions (Tue/Thu/Sat × 2 wks) + 4 Teleconsult days |
| Book token #1 (guest) | 201, token 1, ETA **09:00**, queue_pos 1 |
| Book token #2 | token 2, ETA **09:10** (start + 1 × 10 min) |
| Fill a cap-2 session, book 3rd | **409** "session full" |
| Guest booking missing name/phone | **400** |
| Materialiser idempotency | 2nd run creates 0 |
| Appointment list | OPD rows carry `token_number` + `estimated_visit_time` |

**Known follow-ups** — caregiver "acting-for" OPD booking (`/opd` currently books self-or-guest only; `TODO(prashant)` in `appointments.py` for the `X-Acting-For` dependent path once the portal OPD UI lands); Aria voice OPD branch deferred to a P2B follow-on. **P2C queue orchestrator is the next PR.**

### M19.9-P2A — Dual-mode scheduling: availability foundation (May 30 2026)

**Phase 2A of the dual-mode scheduling roadmap** (`docs/dual-mode-scheduling-design.md`). Ships the data foundation + the doctor self-service availability editor. OPD token booking (P2B), queue orchestrator (P2C), live tracker (P2D), and analytics (P2E) follow in subsequent PRs.

**Migration 0013** (`0013_dual_mode_scheduling.py`) — applied; head is now `0013`.
- 4 new tables: `doctor_availability`, `availability_override`, `opd_session`, `doctor_analytics`.
- `slots.mode` (ENUM, backfilled `TELECONSULT`); `appointments` gains `session_id`, `token_number`, `estimated_visit_time`, `actual_start_time`, `actual_end_time`, `no_show_at`, `is_walk_in`, and a `ck_appt_session_xor_slot` CHECK constraint (every appointment is OPD-token XOR Teleconsult-slot). `appointments.slot_id` relaxed to nullable (OPD appts have no slot).
- All timestamp columns use `server_default=sa.func.now()` (the P2A bug that initially 500'd inserts — fixed by matching the pharmacy-migration pattern).

**Models** — `models/doctor_availability.py` (DoctorAvailability + AvailabilityOverride + AvailabilityMode/AvailabilityOverrideAction enums), `models/opd_session.py` (OpdSession + OpdSessionStatus), `models/doctor_analytics.py` (DoctorAnalytics). `Slot.mode` + Appointment token/queue columns + `AppointmentStatus.{waiting, in_consultation}` added. `models/__init__.py` exports all 7 new symbols.

**Schemas** — `schemas/doctor_availability.py` with mode-aware validation: OPD requires `max_capacity ≥ 1` + null `slot_duration_minutes`; Teleconsult requires `slot_duration_minutes` + null `max_capacity`. The capacity invariant (doctor's number = token count) is enforced at the schema boundary.

**Service** — `services/doctor_availability_service.py`: `list_availability`, `add_rule` (non-overlap across modes), `update_rule` (rejects lowering OPD capacity below already-issued tokens), `delete_rule` (409 if future bookings on that weekday), `add_override`, `delete_override`. Cross-doctor access → 404.

**Routes** — 6 new under `/api/doctor/me/availability/*` in `doctor_portal.py` (GET/POST/PATCH/DELETE rules + POST/DELETE overrides), all `get_current_doctor`-gated.

**Seed** — `seed.py:seed_doctor_availability_and_analytics()` (fans `available_days` → OPD 09-11 cap 30 + Teleconsult 16-18 15-min, materialises 14 days of OPD sessions, cold-start analytics). Plus a standalone idempotent `backfill_doctor_availability.py` (matches the `seed_pharmacy.py` pattern) that ran against the 245 real doctors **without** wiping: created 245 analytics rows, 1,860 availability windows, 1,860 OPD sessions. Re-run adds 0.

**Frontend** — `lib/api.ts` `availabilityApi` block + types + a new `del()` DELETE helper. New `components/doctor/schedule/AvailabilityEditor.tsx` — weekly grid + add-window form where **OPD shows a required "Patients to screen (max tokens)" input** and Teleconsult shows "Slot length (min)". `/doctor/schedule` now has a "Week View / My Availability" tab toggle. Full `t.doctor.schedule.availability.*` i18n in en + hi.

**Smoke-tested live** (signed in as Dr. Pooja Yadav, `available_days=['Tue','Thu','Sat']`):
| Action | Result |
|---|---|
| GET availability | 6 rules (Tue/Thu/Sat × OPD+Teleconsult) — **matches her public profile** |
| Add OPD window with capacity | 201, returns the rule |
| Add overlapping window | **400** "overlaps an existing OPD window" |
| PATCH lower capacity (no issued tokens) | 200 |
| DELETE window | 204 |
| Cross-doctor PATCH on Pooja's rule | **404** |
| Add OPD missing capacity | **422** (schema) |

**The discrepancy this fixes** — M19.9-P1 synced the doctor portal's *schedule view* to the real slot table. P2A gives the doctor *control* over that schedule: they now declare their own working windows + OPD capacity, which (in P2B) will drive session materialisation + token caps end-to-end.

**Outstanding (next PRs)** — P2B OPD token booking + public booking split + Aria branch; P2C queue orchestrator; P2D SSE tracker; P2E analytics.

### M19.9-P2-PLAN — Dual-mode scheduling design locked (May 30 2026)

**What this is** — A planning artifact, not application code. The full 4-5-week roadmap for **dual-mode scheduling** (OPD predictive token queue + Teleconsult fixed slots) has been spec'd, reviewed, and locked. Implementation will land as **5 separate PRs** (P2A → P2E) over the next 4-5 weeks.

**Deliverables in this turn**
1. **`docs/dual-mode-scheduling-design.md`** (~21 KB, 10 sections) — the source of truth for the next 4-5 weeks. Covers: goals + non-goals, data model (4 new tables + Slot/Appointment extensions), state machines, API contract, frontend surfaces, ETA + analytics algorithm, edge cases (walk-in / no-show / late doctor / caregiver), migration story for existing demo data, phased rollout breakdown, risks + mitigations.
2. **`backend/alembic/versions/0013_DRAFT_dual_mode_scheduling.py.draft`** — full draft migration with the four new tables (`doctor_availability`, `availability_override`, `opd_session`, `doctor_analytics`) + column extensions on `slots` and `appointments`. **Marked `.draft` so `alembic upgrade head` does not pick it up.** Rename to `0013_dual_mode_scheduling.py` when P2A starts.
3. **Migration head still `0012`** — verified with `alembic heads`.

**Locked design decisions** (from the May 30 questionnaire)
| Question | Answer |
|---|---|
| Data-model split | `Slot` = Teleconsult only (existing rows backfill to `mode='TELECONSULT'`); new `OpdSession` table for OPD with atomic token counters. |
| Walk-ins / no-shows | Walk-ins go to **end** of queue. No-shows skip cleanly, don't count toward rolling avg. |
| Sessions per day | **Multiple** OPD sessions per day, each with its own token sequence (e.g. Mon morning #1-30, Mon evening #1-20). |
| **OPD capacity** | **Doctor-controlled.** The doctor sets `max_capacity` (how many patients they'll screen) per OPD session — that number is the single source of truth for how many tokens can be issued. No auto-computed capacity. Online/Aria booking can never exceed it (409 "session full"); only front-desk walk-ins can, as a conscious override. Doctor can raise/lower the cap mid-session (can't lower below tokens already issued). Captured as the ⭐ **INVARIANT** callout at the top of the design doc. |
| Commit level | **Plan + draft migration**, no app code. Await sign-off before P2A. |

**Phase breakdown** (each is a separate PR; each ends with a working app)
- **P2A** (~1 week) — apply migration 0013, models + schemas, `doctor_availability_service` (CRUD + non-overlap validation), 6 doctor endpoints, "Availability" tab on `/doctor/schedule` editor, seed extensions.
- **P2B** (~1 week) — `OpdSession` materialisation worker, `opd_booking_service` (token issuance with `SELECT FOR UPDATE`), public booking UI split into OPD / Teleconsult tabs, Aria voice flow branch.
- **P2C** (~1 week) — doctor queue orchestrator routes + `/doctor/queue/today` UI; prescription-on-Complete; state machine end-to-end.
- **P2D** (~3-5 days) — SSE live tracker (`/api/sessions/{id}/stream`), patient portal `/portal/appointments/[id]` tracker page, 5-min keepalive recompute.
- **P2E** (~3-5 days) — `DoctorAnalytics` rolling-window computation, cold-start handling, ETA push pipeline.

**Status today** — Waiting on green light to start P2A. No app behaviour changes in this turn — the design doc + draft migration are pure documentation.

### M19.9-P1 — Doctor portal schedule synced to real DB (Phase 1 of self-service availability) (May 30 2026)

**Symptom** — Dr. Pooja Yadav's profile page (public) said "Available Days: Tue · Thu · Sat" and only allowed booking on those days. But her doctor portal `/schedule` showed slots **every weekday** (Mon-Fri 9 AM-5 PM). Same person, two different views — the kind of inconsistency that breaks patient trust.

**Root cause** — the schedule endpoints (`GET /api/doctor/schedule`, `PATCH /schedule/slots/{id}`, `POST /schedule/block`) were backed by an in-memory `_SCHEDULE_SLOTS` dict that auto-filled every weekday from a `_slot_template()` helper, with a hard-coded `_DOCTOR_ID = "d-drsharma"`. It was a demo playground built when the doctor portal first shipped; it never connected to the real `slots` table or read `Doctor.available_days`. Two completely independent sources of truth.

**Phase 1 fix (this PR)** — swap the in-memory mock for the real DB.

- **Migration 0012** — `slots.is_blocked BOOLEAN` + `slots.block_reason VARCHAR(200)` so the schedule state machine has a place to persist BLOCKED (separate from BOOKED which uses `is_booked` + `appointment_id`). Mutually exclusive at the service layer.
- **`Slot` model** — added the two columns + docstring documenting the AVAILABLE / BOOKED / BLOCKED state machine.
- **`doctor_service.py`** — three new functions:
  - `get_my_schedule(doctor_id, doctor_name, start_iso, db)` — Mon→Sun view; single `SELECT … LEFT JOIN appointments LEFT JOIN patients … WHERE doctor_id = ? AND date BETWEEN ? AND ?` (no N+1).
  - `toggle_slot_block(slot_id, doctor_id, status, reason, db)` — flip a slot AVAILABLE↔BLOCKED; raises `LookupError` if the slot doesn't belong to the signed-in doctor (cross-doctor auth defence), `PermissionError` if BOOKED.
  - `block_time_range(doctor_id, date, start, end, reason, db)` — bulk-block every AVAILABLE slot in `[start_time, end_time)`. Booked slots skipped silently.
- **`doctor_portal.py`** — replaced the three route bodies. Each now uses `get_current_doctor` + `get_db` and resolves the signed-in doctor's `Doctor` row before calling the service. Dropped the now-unused helpers `_SCHEDULE_SLOTS`, `_ensure_week_seeded`, `_bind_today_bookings`, `_slot_template`, `_WEEKDAY_SHORT`, `_start_of_week_monday`. Schemas (`DoctorSchedule`, `ScheduleDay`, `ScheduleSlot`, `ScheduleTotals`, `ToggleSlotRequest`, `BlockRangeRequest`, `BlockResult`) kept intact — the frontend response shape is unchanged, so `/doctor/schedule/page.tsx` needs zero updates.
- **Cross-doctor authorization** — every mutation looks up the slot by id AND verifies `slot.doctor_id == user.doctor_id`. Another doctor probing a sibling's slot id gets a 404, not a 200.

**Smoke-test (live, signed in as Dr. Pooja Yadav, `available_days=['Tue','Thu','Sat']`):**

| Endpoint | Result |
|---|---|
| `GET /schedule` | Doctor Pooja Yadav. Range 2026-05-25 → 2026-05-31. Mon=0 slots, Tue=10, Wed=0, Thu=10 (1 booked), Fri=0, Sat=10, Sun=0. **Matches the public profile page.** |
| `PATCH /schedule/slots/{id}` (block Tue 09:00 as "Lunch") | 200 — `is_blocked=true`, `block_reason="Lunch"` persisted in DB. |
| `POST /schedule/block` (Thu 14:00–15:00 as "Conference") | 200 — 2 slot IDs returned, blocked count for Thu went 0 → 2. |
| `PATCH /schedule/slots/{poojaSlotId}` while signed in as Dr. Pandey | **404** — defence-in-depth working. |

**The 3 follow-up phases** (planned but NOT shipped here):

- **Phase 2 — Doctor availability editor** (~1 week). New `doctor_weekly_templates` table per doctor. Editor UI on `/doctor/schedule` for picking working days, OPD vs Teleconsult time-blocks within each day, and slot length. Background job regenerates `slots` rows for week+1 onward when the template changes. Removing a day blocked if existing bookings exist on it.
- **Phase 3 — Approval workflow** (~1 week). New `doctor_availability_requests` table. Sensitive edits (adding days, extending hours, enabling teleconsult) flow through `pending → admin approval → live`. Removals + shrinking auto-approved. Notifications to the requesting doctor.
- **Phase 4 — Facility admin role + portal** (~3-5 days). New `facility_admin` UserRole scoped per hospital. Admin queue at `/admin/facility/availability-requests` with approve/reject + reason. Reuses the Phase 3 model.

Locked design decisions for those phases (per the user's M19.9 questionnaire): per-time-block OPD/Teleconsult granularity, sensitive-fields-only approval, block-removal-if-bookings-exist.

### M19.8 — Public Navbar shows real patient identity + nested logout (May 29 2026)

**Symptom** — when a patient was signed in and visited a public page (home, doctors, hospitals, specialties), the Navbar showed a generic "Patient Portal" link plus a standalone logout icon next to it. Looked nothing like the in-portal `PatientHeader` (which shows the patient's actual name chip with a dropdown containing My Profile + Logout).

**Fix** — extracted the patient name-chip + dropdown into a shared component and pointed both surfaces at it.

- **New shared component** `components/patient/PatientUserMenu.tsx` — exports `<PatientUserMenu>` (chip + dropdown widget) and `usePatientDisplayName()` (the dashboard-query name-hydration hook). Same behaviour as the original inline implementation: outside-click + Escape + route-change auto-close, dashboard query hydrates `displayName` in Zustand once for the whole session. Dropdown rows: **Open portal** (`/portal`) · **My Profile** (`/portal/profile`) · **Logout** (uses `useSignOut` so the refresh token is revoked server-side).
- **`PatientHeader.tsx`** — removed the inline `UserMenu` + `usePatientDisplayName` (~130 LOC) and imports the shared component. Now a thin wrapper around the bell + caregiver switcher + shared menu.
- **`components/layout/Navbar.tsx`** — replaced the desktop "Patient Portal" button + standalone Logout icon with `<PatientUserMenu />`. The mobile drawer footer's two-row "Patient Portal + Logout" block now renders a `<MobilePatientMenu>` that mirrors the dropdown contents as flat stacked rows (identity header + Open portal + My Profile + Logout). Dropped the direct `clearAuth` reference in favour of `useSignOut` for proper server-side revocation.

**Result** — a signed-in patient sees the same name chip (e.g. "Shivani Khanna" with the `+91 …` line) and the same dropdown on every page of the app — public marketing pages, doctor list, hospital list, AND inside the portal. Logout always lives inside the chip's dropdown, never as a stranded button.

### M19.7 — Aria knowledge base sourced from saralhealthcare.in (May 29 2026)

**Why** — The KB was deliberately demo-scoped (25 chunks, "what the repo delivers"), so questions like "address of Saral Lucknow?" or "where can I do dialysis?" hit the scope-guard fallback. Aria couldn't answer the most natural patient questions.

**Fix** — Fetched authoritative facts from `saralhealthcare.in` (homepage, about-us, contact-us pages) and cross-verified with the seeded backend (`/api/hospitals`, `/api/specialties`).

**Changes**
- `backend/knowledge_base/regency_knowledge.md` — chunk count **25 → 33**.
  - **`RH-IDENTITY-001`** rewritten with verified founding year (1995), founder (Dr. Uma Chawla — Founder & MD), tagline (*"Your Partner In Health For Life"*), network stats (1,000+ beds, 200+ super-specialists, 4,000+ staff, 60 lakh+ lives, "first multi-specialty tertiary care corporate hospital in Uttar Pradesh").
  - **`RH-EMERGENCY-001`** updated with verified network helpline (9228052805), toll-free ambulance (1800 123 1337), national emergency (112). Mentions every emergency-capable Saral facility.
  - **`RH-FACILITIES-001`** rewritten with the network overview: **6 hospitals + 1 satellite clinic across 4 cities**.
  - **8 new per-facility chunks** (1 per location) each carrying verified street address, helpline + local landline, email, accreditation, capacity, specialties on site:
    - `RH-FACILITY-KANPUR-T1` — A2, Ashok Nagar (flagship, 1995, NABH)
    - `RH-FACILITY-KANPUR-T2` — A4, Ashok Nagar (Cancer + GI, Tower-2)
    - `RH-FACILITY-KANPUR-RENAL` — 113/104A, Swaroop Nagar (dialysis + transplant, first kidney-dedicated hospital in UP)
    - `RH-FACILITY-KANPUR-SUPER` — 14/122, Opp. PPN Market (super-specialty OPD)
    - `RH-FACILITY-KANPUR-GOVIND` — 16/17, Block K, Govind Nagar
    - `RH-FACILITY-LUCKNOW` — Khurram Nagar Ring Road (2003, NABH)
    - `RH-FACILITY-GORAKHPUR` — Medical College Road (2010, info.gkp@saralhealthcare.in)
    - `RH-FACILITY-KANNAUJ` — Kazi Tola, Kannauj (satellite OPD)
  - **`RH-SPECIALTIES-001`** expanded from ~12 specialties to the full 23 with city-availability hints + PET-CT mention + cross-reference to Renal Sciences specialty hospital.
  - Scope-contract note in the file header updated to reflect that the KB now covers **both real network facts AND demo platform features**.
- `backend/app/aria/prompts.py` — `EMERGENCY_RESPONSE` template (EN + HI) updated to use the verified **9228052805** helpline + **1800 123 1337** toll-free ambulance + **112** national, replacing the stale `0512-308111` number that had drifted from the real network helpline.

**Verified live** — restarted backend, BM25 retriever now reports `chunks_loaded: 33`. Sample answers (all returned with verified facts, zero hallucination):

| Question | Aria answers with |
|---|---|
| "Address of Saral Lucknow?" | "Khurram Nagar Ring Road, Lucknow, Uttar Pradesh" |
| "Where can I get cancer treatment?" | Tower-2, A4 Ashok Nagar, with PET-CT + chemo + GI surgery |
| "गोरखपुर अस्पताल का पता क्या है?" | "Medical College Road, Gorakhpur, Uttar Pradesh" (Hindi) |
| "Who founded Saral?" | "Dr. Uma Chawla in 1995, Founder & Managing Director" |
| "Ambulance number?" | 9228052805 + 1800 123 1337 toll-free + 112 (hard-route template) |
| "Where can I do dialysis?" | Saral Renal Sciences Hospital, 113/104A Swaroop Nagar, 0512 3501616 |
| "Does Saral do kidney transplant?" | Yes — Saral Renal Sciences specialty hospital |
| "How many beds at Lucknow? NABH?" | "~250 beds, NABH accredited" |

**Maintenance** — re-run the KB update if saralhealthcare.in changes a phone number, opens a new facility, or adds a new specialty. The chunks are independently retrievable so individual updates don't require re-balancing.

### M19.6 — Voice booking tap-or-speak pickers + available-days projection (May 29 2026)

**Symptom** — voice booking forced the patient to cycle through doctors / slots one-by-one ("Doctor 1 of 3 …" → "next" → "Doctor 2 of 3 …"), which is slow. The date step was guess-and-check: patient said "Monday" → backend returned 0 slots → Aria said "no slots, try another day" → patient said "Tuesday" → repeat. No way to see the doctor's actual schedule.

**Fix**
- **Backend** — new endpoint `GET /api/aria/booking/available-dates?doctor_id=UUID&days=14` returns the days within the next N where the doctor has at least one bookable slot, with weekday name + slot count per day. Single `GROUP BY date` query; weekday computed in Python for SQLite/Postgres compatibility. Schema: `AriaBookingAvailableDate` + `AriaBookingAvailableDatesResponse`.
- **Frontend hook** (`useVoiceBooking`) — new `availableDates` + `isLoadingDates` state. Fetched whenever the patient picks a doctor (via voice "yes" or tap). New tap-action helpers `pickDoctor(index)`, `pickDate(isoDate)`, `pickSlot(index)` that mirror the voice success branches — same state mutations, same ack feedback. The patient can fluidly mix voice and tap at every step.
- **Frontend panel** (`VoiceBookingPanel`) — three new picker grids rendered above the mic on `doctor_pick` / `date` / `slot_pick` steps:
  - **Doctor cards** — full list of candidates, each card shows initial badge, name, specialty, hospital + city, rating, fee. Tap to select. The currently-cycled candidate (via voice "next"/"prev") shows a cyan ring.
  - **Date chips** — 3-column grid of available days, each chip shows weekday (`Sat`), day-of-month (`30`), and slot count (`9 slots`). Only days with slots appear — no more "no slots, try another day" loops.
  - **Time-slot chips** — 3-column grid of slot times. Tap to select.
- **i18n** — added `t.aria.booking.voice.{orTapBelow, pickADoctor, availableDays, availableSlots, loadingDates, noAvailableDates, slotsLabel}` in both `en.ts` and `hi.ts`.

**Result** — the panel now shows all options at once. Patient with vision can tap whatever they want (one tap from doctor to date to slot). Patient who can't read can still say "yes" / "first" / "next" / a date. The two paths share state — a tap and a voice command are interchangeable at every step.

**Verified** — `GET /api/aria/booking/available-dates?doctor_id=…&days=14` returns the doctor's true working pattern (Sat 9 slots / Tue 9 / Thu 9 / Sat 6) instead of forcing the patient to guess. No 500 anywhere — slot fetch was already 200-with-empty-list for unavailable dates.

### M19.5 — Voice booking 500 (MultipleResultsFound on Patient lookup) (May 29 2026)

**Symptom** — confirming a voice booking returned HTTP 500 "Internal Server Error" for any phone whose User already had 2+ Patient rows attached. The voice booking panel showed the generic failed-card without surfacing the cause.

**Root cause** — `aria_service.book_via_aria` looked up the existing Patient using `select(Patient).where(Patient.user_id == user.id).scalar_one_or_none()`. The caregiver subsystem legitimately attaches multiple Patient rows to a single User (self + dependents whose phone matches). When more than one row exists, `scalar_one_or_none()` raises `sqlalchemy.exc.MultipleResultsFound` — which bubbled up as 500 because only the `svc_book` call was inside a try/except. The project's `backend/CLAUDE.md` explicitly lists this as an anti-pattern: *"`scalar_one_or_none()` on Patient.user_id lookups — use the oldest-Patient-wins pattern in auth_service. The caregiver subsystem makes 1:1 user↔patient untrue."*

The bug also fires whenever two parallel voice bookings race to create patients for the same phone — first thread inserts the User+Patient, second thread reads the User but doesn't see the Patient yet, creates another, and the next booking trips the 500.

**Reproduced via curl** by adding a second Patient row attached to an existing User's `user_id` (simulating a caregiver dependent), then posting `/api/aria/booking/confirm` with that phone → HTTP 500. After the fix the same request returns HTTP 200 with the success message + booking reference.

**Fix**
- `aria_service.book_via_aria` — switched the Patient lookup to the "oldest-Patient-wins" pattern from `auth_service`: `.order_by(Patient.created_at.asc()).limit(1).scalars().first()`. This always picks the self-Patient (which is always the oldest, because dependents are added later).
- Wrapped the entire User + Patient identity step in a try/except. Any DB-layer failure (unique constraint races, orphan rows, network blips) now returns a localized `success: false` ("I couldn't save your details. Please call 92 2805 2805 for assistance." / "अपॉइंटमेंट दर्ज करने में दिक़्क़त है…") instead of a raw 500. The voice booking panel's M19.2 message-surfacing change reads that message directly so the patient sees a useful next step.
- `db.rollback()` on the failure branch so the broken state doesn't poison subsequent calls on the same session.

**Smoke-tested** end-to-end:
| Scenario | Before | After |
|---|---|---|
| Phone with 1 Patient row | 200 ✓ | 200 ✓ (unchanged) |
| Phone with 2+ Patient rows (caregiver) | **500** ❌ | 200 ✓ (Hindi + English variants) |
| Brand-new phone | 200 ✓ | 200 ✓ (unchanged) |

### M19.4 — Aria panel sizing: top-of-screen clearance (May 29 2026)
- Follow-up to M19.3 — the desktop side panel was also overlapping the language toggle + patient-login icons at the top of the page. The panel anchors at `bottom-20` (80 px from the bottom) and grows upward; with the old `max-h-[calc(100vh-6rem)]` cap, the top edge of the panel sat only 16 px below the top of the viewport, swallowing the navbar.
- Both axes now budget for the bottom anchor + sticky top nav:
  - **Mobile**: `h-[55vh] max-h-[calc(100vh-9rem)]` — bottom sheet, 144 px clearance from the top so `PatientHeader` / `Navbar` + `EmergencyBanner` stays tappable.
  - **Desktop**: `sm:h-[640px] sm:max-h-[calc(100vh-13rem)]` — side panel, 208 px clearance from the top. Reduced default height from 720 → 640 px so the panel doesn't dominate tall monitors.
- File: `components/aria/AriaWidget.tsx`. Docstring at the top of the file updated to reflect the new dimensions.

### M19.3 — Aria mobile bottom-sheet height (May 29 2026)
- Mobile height was `h-[75vh]` which extended high enough to overlap the sticky top navigation on the patient portal (and the emergency banner + navbar on public pages). Superseded by M19.4 above — that turn also fixed the desktop side panel which had the same overlap issue. — `components/aria/AriaWidget.tsx`

### M19.2 — Booking-confirm failure handling + mobile layout (May 29 2026)

**Symptom** — after the patient confirmed all 8 voice slots and said "yes" to the final readback, the panel showed a generic "Booking failed. Please try again or use the form." with no way to recover and no clue what went wrong. Mobile rendering of the slot summary truncated every value to "Specialty: Neur…" / "Doctor: Dr. Abh…" so the patient couldn't verify what they'd just said.

**Root cause** — three independent issues:
1. The panel's `failed` step rendered the static `prompts.failed` i18n string and ignored `bookingResult.message`, which is where the backend's actual rejection lives ("I'm unable to book this slot right now. Please call 92 2805 2805."). The most common rejection is HTTP-200-with-`success:false` for slot-already-booked races (patient took too long mid-flow, or said "yes" twice and the second submit 409'd).
2. The `failed` step was terminal — no retry button, no path back to `confirm`. Only escape was the X.
3. The desktop chat panel was 240 px wide with a 2-column slot summary, leaving each cell ~110 px → every value truncated.

**Fix**
- `useVoiceBooking.ts` — `confirm` case guards against double-submit (`if (isBooking) break`) and validates every slot is present before POSTing. Catch block now tries to parse `err.body` as JSON to extract the FastAPI `detail` field for real network failures. New `retryBooking()` action rewinds `failed` → `confirm` (re-uses the same slots, just re-fires the POST) with a "restarted" feedback bump so the panel re-speaks the readback.
- `VoiceBookingPanel.tsx` — `buildPromptForStep` for `failed` and `done` now prefers `bookingResult.message` over the static i18n strings, so patients see the real backend reason. Added a "Try again" button + repositioned the "Use the form instead" button on the failed card. Slot grid switches to single-column on terminal states (done/failed) where the patient needs to read full values, stays 2-column during in-progress steps. Replaced `truncate` with `break-words` so long values wrap to a second line instead of vanishing.
- `AriaWidget.tsx` — bumped desktop panel width from `sm:w-[240px]` → `sm:w-[320px]`. Voice booking's slot summary now fits without ellipsis on desktop. Mobile bottom-sheet layout unchanged.
- Mic button + slot icons bumped to larger sizes on mobile (`h-14 w-14`, was `h-12 w-12`) — meets the 44 pt touch-target floor.
- `i18n` — added `t.aria.booking.voice.retryAgain` ("Try again" / "फिर से कोशिश करें") in both locales.

**Smoke-tested** via curl: successful booking returns `success:true` + reference (panel now reads back full message); replay on a now-booked slot returns `success:false` + the localized reason ("I'm unable to book this slot right now…") — panel now surfaces that string instead of swallowing it.

### M19.1 — Voice booking conversation flow hotfix (May 29 2026)

End-to-end testing surfaced four defects that broke the conversation after the doctor was picked. Patient couldn't progress to slot picking because:

1. **Retry messages were silent.** `retry()` set the `feedback` field but the panel's `useEffect` only spoke on **step change**. Failed extractions left the panel mute and the patient looped saying the same thing.
2. **"No slots on this day" was silent** — same root cause.
3. **Candidate cycling was silent.** When the user said "next", `candidateIndex` advanced but the new doctor / slot name wasn't read aloud because the speak effect dedupes on `step` alone.
4. **`date` step silently hung** if `slots.doctor` was momentarily null (closure race after the doctor_pick → date transition).
5. **TTS got chopped.** `AriaChat.onSpeak` called `speechSynthesis.cancel()` before every `.speak()`, so the ack ("Got it — Dr. Sharma") got killed mid-stream when the next prompt ("Which day?") fired 250 ms later.

**Fixes**
- `useVoiceBooking.ts` — feedback is now a structured `{messageKey, vars, tone, id}` object with a monotonic `id` counter so the panel can speak even when two consecutive feedback events share the same key (e.g. two `retry-date` in a row). Added a `sideStep()` helper for candidate cycling, distinct from `advance()` (full step change) and `retry()` (failure budget bump). `date` step now uses `slots.doctor ?? doctorCandidates[candidateIndex]` as a defensive fallback and surfaces network failures via `retry("no-slots")` instead of swallowing them. Added explicit `try/catch` around the `bookingSlots` call.
- `VoiceBookingPanel.tsx` — rewrote the speak effect to (a) speak the localized ack/retry text whenever `feedback.id` bumps, then (b) speak the next prompt 250 ms later whenever `step:candidateIndex` changes. Added a `buildFeedbackText()` mapper from `VoiceFeedbackKey` → i18n strings under `t.aria.booking.voice.{ack,retry}.*`. Flushes `speechSynthesis` on unmount.
- `AriaChat.tsx` — removed `speechSynthesis.cancel()` from `onSpeak` so utterances queue instead of overwriting. Cancel still happens on panel close + on patient-initiated stop.

Result: the patient now hears every transition — "Got it — Dr. Sharma. Which day?" → "Got it — May 30. Slot 1 of 9, 9 AM. Say YES or NEXT." → retries on bad input speak the retry guidance instead of leaving the panel mute.

### M19 — Voice-driven appointment booking + STT thinking-bug fix (May 29 2026)

**Why** — many Saral patients are semi-literate and can't fill the on-screen booking form. Voice is the right modality, but only if Aria stays out of the way while the patient is still composing. Two problems shipped together:

1. **Voice-only booking** — a brand-new turn-based conversational flow that takes the patient from `"I want to book"` to `"Booked"` without touching a form.
2. **Premature "thinking" bug** — `useAriaVoice` was set to `continuous: false`, so the browser's STT engine fired `onend` on the first silence (~1–2 s) and the chat panel went "Aria is thinking…" while the patient was still mid-sentence.

**Backend**
- ✅ New extractor module `backend/app/aria/booking_voice.py` (~520 LOC) with 8 deterministic extractors: `extract_specialty`, `extract_city`, `extract_date`, `extract_phone`, `extract_name`, `extract_complaint`, `extract_yes_no`, `extract_index`. Handles English + Hindi (Devanagari + transliterated) including "double 9 triple 8 …" colloquialisms and Devanagari numerals (०१२). Synonym map for specialties (heart → Cardiology, दिल → Cardiology). Fuzzy matching via `difflib.SequenceMatcher` with 0.6 ratio floor.
- ✅ **Devanagari tokenization gotcha** — `re.findall(r"\w+", text)` was splitting conjuncts like `हाँ → ह`. Replaced with a whitespace-based `_tokenize()` helper that preserves conjuncts. Use it everywhere instead of raw `\w+` regex.
- ✅ New endpoint `POST /api/aria/booking/extract` — stateless `{field, text, locale, candidates}` → `{field, value, confidence, alternatives}`. Wired in `routers/aria.py`.
- ✅ New schemas in `schemas/aria.py`: `VoiceBookingField` Literal, `BookingExtractRequest`, `BookingExtractResponse`.
- ✅ Smoke-tested across all 8 fields in both English and Hindi.

**Frontend**
- ✅ Premature thinking bug fixed — `useAriaVoice` now uses `continuous: true` with an explicit-stop pattern. Patient taps mic once to start, speaks at their own pace (live transcript), taps mic again to send. Hard cap at 30 s (`MAX_RECORDING_MS`) as a kiosk safety net. `intentionalStopRef` distinguishes user-driven stops from spontaneous browser `onend` events. — `components/aria/useAriaVoice.ts`
- ✅ New state-machine hook `useVoiceBooking` (~430 LOC). Steps: `specialty → city → doctor_pick → date → slot_pick → name → phone → phone_confirm → complaint → confirm → booking → done | failed`. Per-step failure budget (3 retries) → `needsFallback` flag for the panel. — `components/aria/useVoiceBooking.ts`
- ✅ New compact `<VoiceBookingPanel>` (~250 LOC): current prompt + push-to-talk mic + live transcript + filled-slots checklist + fallback banner. Uses its own `useAriaVoice` instance insulated from main chat. Speaks every prompt via `SpeechSynthesisUtterance` (respects user's mute preference). — `components/aria/VoiceBookingPanel.tsx`
- ✅ `<AriaChat>` integration — new "🎙️ Book by voice" button next to the existing "Book Appointment" form chip. Mutually exclusive with the form panel. After 3 failures the voice panel surfaces a "Use the form instead" CTA that switches to `<BookingFlow>`.
- ✅ `ariaApi.bookingExtract` helper + `BookingExtractRequest` / `BookingExtractResponse` / `VoiceBookingField` types added to `lib/api.ts`.

**i18n** — full namespace `t.aria.booking.voice.*` in both `en.ts` and `hi.ts`: `startButton`, `panelTitle`, `cancel`, `switchToForm`, `tapToSpeak`, `tapToStop`, `listening`, `processing`, `currentStep`, `slotLabels` (8), `prompts` (13), `retry` (10), `ack` (13), `fallbackBanner` — about 60 new keys per locale.

**Outstanding (next iteration)**
- Whisper-via-backend STT for the voice booking pipeline. Currently uses browser `SpeechRecognition` for parity with the rest of chat; Whisper gives significantly better Hindi accuracy and accent robustness. Frontend already has a `transcribe()` helper hitting `/api/aria/transcribe` — wire it in `<VoiceBookingPanel>` behind a feature flag.
- Slot-confirmation audio cues (a soft chime) for each successful extraction so the patient gets a non-verbal "good, moving on" signal.
- Persist in-flight voice bookings to Redis so a kiosk reload doesn't lose state. Currently the slots are wholly client-side.
- Backend unit tests for `booking_voice.extract_*`.

### M18 — Aria-booking CTA wiring reverted (May 29 2026)
- ✅ Rolled back the M13 wiring that routed public "Book Appointment" CTAs through Aria's consent + BookingFlow. The conflation between Aria's chatbot consent and the formal booking-flow consent was confusing users — clicking a "Book Appointment" button on `/doctors` (or `/home` hero) shouldn't pop a chatbot's DPDP dialog. Aria is a separate service.
- ✅ **CTAs restored**:
  - `frontend/app/(public)/home/page.tsx` hero "Book Appointment" → `<Link href="/doctors">` (pick a doctor first, then book on their profile)
  - `frontend/components/doctors/DoctorCard.tsx` "Book Appointment" → `<Link href="/doctors/{id}#book">` (doctor profile with inline slot picker)
- ✅ **Zustand slice removed** — `ariaInitialAction` + `openAriaWithBooking()` + `clearAriaInitialAction()` dropped from `lib/store.ts`. Cleaned up the consumer logic + the unused `useAppStore` import in `components/aria/AriaChat.tsx`.
- ✅ **Aria's consent dialog timing unchanged** — still appears the first time the user opens Aria each session, before any PII is collected. DPDP-safe. Once accepted, persisted via Zustand `consentGiven` so it isn't asked again that session.
- ✅ **Docs updated** — `frontend/ARCHITECTURE.md` (removed Aria-launch slice section), M13 entry above flagged as reverted.

### M17 — Doctor's Co-Pilot portal removed (May 29 2026)
- ✅ **Standalone `/copilot` portal retired end-to-end**. The Doctor's Co-Pilot page (an AI playground at `/copilot` with patient brief + standalone SOAP authoring) was overlapping the doctor portal's embedded `AICopilotSidebar` (drug interactions, brief, SOAP) and was never wired into a daily workflow. Removed in full so the staff hub stops advertising a dead surface.
- ✅ **Backend deleted** — `routers/copilot.py`, `services/copilot_service.py`, `schemas/copilot.py`, `tests/test_copilot.py`. Unmounted `app.include_router(copilot.router)` in `app/main.py`. Removed the orphan `GET /api/appointments/{id}/soap-note` endpoint + `appointment_service.get_soap_note_for_appointment` (nothing called it after the page went away).
- ✅ **SOAPNote model preserved** — table + back-populates relationships on `Appointment` + `Doctor` left intact (no destructive migration). A future cleanup migration could drop the table if it stays unused; flagged for follow-up.
- ✅ **Frontend deleted** — `app/(admin)/copilot/page.tsx` + folder, `copilotApi` block in `lib/api.ts`, MSW handlers for `/api/copilot/brief` + `/api/copilot/soap`. Removed copilot row from `staff-portal/page.tsx` card grid and the `copilot` branch from `staff-login/page.tsx` (`PortalKey`, `PORTAL_ICON`, `PORTAL_ROLES`, `inferPortalFromNext`).
- ✅ **i18n cleaned** — removed `t.copilot.*` namespace and nested `t.staffLogin.{rolesNeeded,portalTitles,portalSubtitles}.copilot`, `t.staffPortal.cards.copilot`, `t.nav.copilot` from BOTH `en.ts` and `hi.ts`.
- ✅ **Docs updated** — root `ARCHITECTURE.md`, `CODE_DOCUMENTATION_REPORT.md` (this file — §2.13 deleted + renumbered; §M3 references re-pointed to doctor portal), `backend/ARCHITECTURE.md` (§4 router table, §5 services table, §7 AI subsystems, §10 testing), `frontend/ARCHITECTURE.md` (admin map), `frontend/app/(admin)/CLAUDE.md` (portal inventory).
- 🔒 **Doctor portal's embedded `AICopilotSidebar` is NOT this**. That component lives under `components/doctor/ai/` and surfaces inline AI features (drug-interaction checks, patient brief, SOAP authoring) on the clinical canvas. It uses `routers/doctor_portal.py` endpoints, never used `/api/copilot/*`, and continues to work unchanged.

### M16 — Staff portal chrome consolidation + KPI hotfix (May 29 2026)
- ✅ **KPI hotfix** — restored `GET /api/pharmacy/summary` (legacy shape) that was dropped during the B2 rewrite. Front-end `/pharmacy` page polls it for the top-strip KPI cards (SKUs / pending refills / dispensed today / low stock / expiring 30d). Without it the strip skeleton-spun forever across all tabs. Reuses `pharmacy_service.get_inventory_summary` for the FEFO-aware counts so accounting stays consistent. — `routers/pharmacy.py`, `services/pharmacy_service.get_legacy_summary`
- ✅ **Staff chrome moved into PortalLogoBar** — name+role chip + dropdown (Edit Profile + Sign Out) + LanguageToggle now live in the single top bar. Removed the duplicate `PortalHeader` chip + back-link from all admin pages (`operations`, `pharmacy`, `pharmacy/dispense/[id]`, `pharmacy/audit`, `nurse`, `admin/grievances`, `staff-portal`). — `components/layout/PortalLogoBar.tsx`
- ✅ **`/staff/profile` page** — read-only identity (name / email / role) + change-password form using new `POST /api/auth/staff/change-password`. Linked from the user-menu dropdown. AdminGuard is permissive (all staff roles). — `app/(admin)/staff/profile/page.tsx`, `routers/auth.py:staff_change_password`, `lib/api.ts:staffAuthApi.changePassword`
- ✅ **i18n parity** — new `staffPortal.editProfile` + `staffPortal.profile.*` namespace in `lib/i18n/{en,hi}.ts`

### M15 — Backend infra fixes (May 27–29 2026)
- ✅ `.env` path resolution — `Path(__file__).resolve().parent.parent.parent / ".env"` so `pydantic-settings` finds the project-root `.env` regardless of CWD — `app/config.py`
- ✅ Boolean migration defaults — replaced 11 `sa.text("1")` / `sa.text("0")` occurrences with `sa.text("true")` / `sa.text("false")` across 0001 + 0002 (Postgres rejects integer literals for BOOLEAN) — `alembic/versions/0001_initial_schema.py`, `0002_patient_lifecycle_tables.py`
- ✅ Alembic revision ID length — renamed `0007_patient_address_and_consents` (33 chars) → `0007_patient_address_consents` (29 chars) to satisfy `version_num VARCHAR(32)`; updated reference in `0008_patient_district.py`
- ✅ Docker re-create flow documented — `docker compose restart` does not re-read `env_file`; use `docker compose up -d --force-recreate backend` after `.env` edits
- ✅ AuditLog column naming — Python attribute `metadata_` (trailing underscore), DB column `metadata`; pharmacy service uses `metadata_=…` keyword — `models/audit_log.py`, `services/pharmacy_service._audit`

### Outstanding (next milestone candidates)
- Frontend `StaffRole` enum: add `senior_pharmacist` + `inventory_manager` (currently only `pharmacist` is typed)
- Senior-pharmacist review UI for flagged validations + therapeutic substitutions
- Doctor-side approval inbox for therapeutic substitutions (currently raised but no UI)
- Purchase-request approval workflow (status moves `pending → approved → received`)
- Real-time queue updates (WebSocket / SSE — MVP polls)
- Camera barcode scanner (MVP supports text-input scan only)
- Nurse portal backend router
- Admin review panel for `pending_consent` relationships
- APScheduler jobs: minor-turns-18, annual re-consent ping, expired-token sweeper, near-expiry batch nudges
- ABDM gateway client
- Document-upload S3 pipeline
- Real DLT-registered SMS gateway
- Jest unit test suites (frontend)
- pytest modules for caregiver / health-insights / billing / notifications / pharmacy

---


## 9. Cross-references

- System design → [`ARCHITECTURE.md`](../ARCHITECTURE.md)
- Quick-start + demo creds + Make commands → [`README.md`](../README.md)
- Aria knowledge source → `backend/knowledge_base/regency_knowledge.md`
- Customer-facing PRDs → project memory (not in-repo)

# IPD (Inpatient Department) Portal — Analysis & Phased Design

> Status: **Proposal / design** (no code yet). This is the Phase-1→4
> blueprint the IPD portal will be built against, in the style of
> [`employee-hr-erp-portal-design.md`](./employee-hr-erp-portal-design.md),
> [`billing-payments-portal-design.md`](./billing-payments-portal-design.md)
> and [`lab-pathology-portal-design.md`](./lab-pathology-portal-design.md).
>
> Author pass: 2026-07-02. Backed by (a) a full audit of the existing
> monorepo (§2) and (b) a comparative analysis of global best-in-class
> inpatient / ADT platforms (§1). Open stakeholder decisions are in §9.

---

## 0. Executive summary

Regency already has **more IPD substrate than any planned portal has ever
started with**. Phase 0 of the Nurse portal introduced the real
bed-management entities (`Ward` / `Bed` / `Admission` in
`backend/app/models/ipd.py`) and a working `/api/ipd/*` ADT core (bed
board, admit, transfer, discharge). The Nurse portal (P0–P4) runs the
clinical inpatient day on top of it (vitals, MAR, tasks, SBAR, care plan,
I/O, escalations), and Billing (E1–E6) already carries IPD accrual
accounts, packages, interim bills, advances and TPA cashless claims.

What Regency does **not** have is the **operational layer of IPD** — the
people and workflows that put a patient *into* that substrate and get them
*out* of it safely and profitably:

- No **admission pipeline**: a doctor cannot "advise admission" from an
  OPD encounter; the Front Desk cannot execute an admission; there is no
  pre-admission queue, no admission number, no payer-mode capture, no
  consent capture at admit time.
- No **bed operations**: beds have a `cleaning` status but no housekeeping
  turnover workflow; no bed classes tied to tariffs; no bed-assignment
  history (so per-day room-rent accrual cannot be automated).
- No **discharge machine**: discharge today is a single status flip. There
  is no discharge initiation, no AI-drafted + HITL-gated discharge
  summary, no nursing/pharmacy/lab/billing clearance gates, no gate pass,
  no LAMA/transfer/death discharge types.
- No **IPD command centre**: no census, occupancy %, ALOS, expected
  discharges, or transfer-pending views for the people managing capacity.

This document specifies the **IPD Portal** that closes those gaps, plus
the **auxiliary upgrades** required in the Front Desk, Doctor, Nurse,
Billing, Pharmacy, Lab, Patient and Operations portals so the whole
ecosystem reads and writes one ADT source of truth.

**Design stance (mirrors the HR-ERP decision): extend, don't reinvent.**
The ADT spine, audit middleware, DPDP consent plumbing, JWT role guards,
bilingual i18n, the notification engine, APScheduler and the unified
`StaffShell` design system all exist. The IPD portal is a **registry
entry + new nav tree + new service layer on the existing spine**, not a
parallel system.

**Four phases (each independently shippable):**

- **Phase 1 — Discovery & repo analysis**: verify/close the audit items
  in §2.4, lock UX alignment (registry entry, accent, nav tree), finalize
  the data-model deltas and stakeholder decisions (§9).
- **Phase 2 — Core IPD + auxiliary updates**: admission pipeline
  (advice → admit), bed operations (classes, turnover, assignment
  history), the IPD command-centre portal, and the Front Desk admission
  desk upgrade.
- **Phase 3 — Integration & global alignment**: milestone-driven
  discharge workflow with AI-drafted HITL summary, room-rent auto-accrual
  into Billing, TPA pre-auth at admission, patient-portal admission card,
  EDD-driven capacity views, slim OT slate.
- **Phase 4 — Testing, pilot (Kanpur) & deployment**.

---

## 1. Competitive global benchmarking

### 1.1 Platforms compared

| Platform | Relevant modules | What it does best (and what we adopt) |
|---|---|---|
| **Epic Systems** (used by Mayo Clinic, Cleveland Clinic, Johns Hopkins) | Grand Central (ADT + bed planning), Transfer Center, Monitor (house-wide census) | The **single bed board as source of truth** — every role (admitting, nursing, EVS/housekeeping, billing) reads one live board. **Milestone-driven discharge**: an Expected Discharge Date (EDD) is set within 24h of admission and every discharge blocker (pending labs, meds to dispense, bill clearance) is a visible milestone. Bed states include a first-class **turnover/cleaning pipeline** with EVS task dispatch. |
| **Oracle Health (Cerner)** | CareAware Capacity Management, Patient Flow, PowerChart inpatient | **Capacity command centre**: house-wide occupancy, pending admits/transfers/discharges as queues with ageing timers; **acuity-aware bed matching** (right patient → right bed class). Real-time location/status pushed to wall boards. |
| **MEDITECH Expanse** | Status Boards, ADT | Role-specific **status boards** derived from one dataset — the same admission renders as a nurse board, a physician rounding list, and a bed-manager view. We already do this (nurse ward board); the IPD portal extends it to bed managers and the front desk. |
| **InterSystems TrakCare** (strong in Asia/ME) | Inpatient administration | Clean **ADT event semantics** (mirror of HL7 A01 admit / A02 transfer / A03 discharge / A11–A13 cancels) with full assignment history — the audit spine we need for per-day room-rent billing and medico-legal reconstruction. |
| **Bahmni / OpenMRS** (open-source, India-proven) | ADT, ward management | Pragmatic **Indian-hospital workflows**: attendant/next-of-kin capture, deposit-before-admission, LAMA/DAMA discharge types, bilingual UI. Validates our DPDP-first, Hindi-parity approach. |
| **Indian commercial HIS** (KareXpert, Medixcel, eHospital@NIC) | IPD, TPA desk | **TPA/cashless pre-auth desk integrated into admission** (not an afterthought), NABH-format discharge summary templates, gate-pass on final settlement. These are table stakes for a UP hospital chain. |

### 1.2 Industry-best practices we adopt (the "global alignment" checklist)

1. **One bed board, many lenses.** A single `bed_assignments` history +
   live board that Front Desk, IPD coordinators, nurses, housekeeping and
   billing all read. No portal keeps its own copy (Epic Grand Central).
2. **ADT as explicit events.** Admit / transfer / discharge / cancel are
   first-class, timestamped, attributable events (TrakCare / HL7 ADT
   semantics) — not column updates. Internally this is the
   `bed_assignments` table + `audit_logs`; externally it future-proofs an
   HL7/FHIR interface (ABDM alignment, §9).
3. **EDD from day 1, milestone-driven discharge.** Expected discharge
   date is captured at admission and drives the command-centre
   "discharges today/tomorrow" queues; discharge is a checklist state
   machine, not a button (Epic).
4. **Bed turnover pipeline.** `occupied → cleaning → vacant` with a
   dispatched housekeeping task and turnaround-time KPI (Epic EVS,
   Oracle Health). Beds never silently re-bookable mid-turnover (the
   existing `BedStatus.cleaning` already guards this — we add the task).
5. **Acuity/class-aware bed matching.** Beds carry a **bed class**
   (General / Semi-private / Private / ICU / HDU…) mapped to tariff items,
   so assignment implies the room-rent rate and payer eligibility
   (Oracle Health + Indian TPA reality).
6. **Pre-auth at the front door.** Insurance/TPA pre-authorization is a
   step *inside* the admission wizard for cashless patients, linked to the
   existing E6 claims engine (Indian HIS standard).
7. **Discharge summary = clinical document with HITL.** AI drafts from
   the stay's structured data (diagnosis, vitals trends, MAR, labs,
   procedures); a doctor **must** accept/edit before it exists — matching
   the repo's hard rule 2 and the SOAP/SBAR precedent.
8. **Command-centre KPIs.** Midnight census, occupancy % (BOR), ALOS,
   bed-turnover interval, pending-discharge ageing — the metrics every
   benchmark platform surfaces to operations (feeds the existing
   Operations dashboard rather than a new one).

### 1.3 Where Regency will *exceed* the imported baseline

- **Bilingual (en/hi) IPD operations UI** — none of the global platforms
  ship Hindi-first ward operations; our i18n parity rule makes it free.
- **AI-drafted discharge summary + SBAR continuity** behind HITL gates —
  Epic/Oracle are only beginning to ship this; we already have the
  streaming + accept/reject pattern in production (doctor portal, nurse
  SBAR).
- **DPDP-native consent + append-only audit on every ADT mutation** —
  compliance-as-architecture rather than a bolt-on module.
- **WhatsApp attendant updates** (Phase 3 option, §9) — reuse the live
  WhatsApp outbound queue to notify the attendant on transfer/discharge;
  a distinctly Indian differentiator no benchmark platform offers.

---

## 2. Current-state repository analysis (post-doc audit)

### 2.1 What already exists (verified in code)

| Layer | Asset | Location | State |
|---|---|---|---|
| Models | `Ward`, `Bed` (+`BedStatus` incl. `cleaning`/`blocked`), `Admission` (status admitted/discharged/cancelled, optional `encounter_id` + `billing_account_id`) | `backend/app/models/ipd.py` | ✅ Live (migrations 0033–0037) |
| Models | Nursing clinical set (vitals, MAR, tasks, handover, care plan, I/O, escalations) | `backend/app/models/nursing.py` | ✅ Live |
| API | `/api/ipd/*` — list wards/beds, `bed-board`, list/create/get admissions, `transfer`, `discharge` | `backend/app/routers/ipd_admissions.py` → `services/ipd_service.py` | ✅ Live |
| API | `/api/nurse/*` — dashboard, vitals, tasks, MAR, handover (AI draft + HITL), care plan, I/O, escalations | `backend/app/routers/nurse_portal.py` | ✅ Live |
| Billing | IPD accrual accounts (`POST /api/billing-portal/accounts/ipd`), advances, packages, interim bills, day-close; TPA cashless claims (E6) | `backend/app/services/billing/` · `routers/billing_portal.py`, `billing_claims.py` | ✅ Live |
| Front Desk | Register/search patient, OPD token + teleconsult booking, check-in board, fee collection | `backend/app/routers/front_desk.py` · `frontend/app/(frontdesk)/frontdesk/` | ✅ Live — **no IPD surface** |
| Frontend | Nurse ward board etc. | `frontend/app/(admin)/nurse/page.tsx` | ✅ Live (single-page) |
| Design system | Unified `StaffShell` + `lib/staff/registry.ts`; accents allocated per portal | `docs/portal-design-system.md` | ✅ Canonical |
| Compliance | Audit middleware (row mutations auto-captured), consent middleware, DPDP docs | `docs/compliance.md` | ✅ Live |
| Roles | `nurse`, `front_desk`, `admin`, billing/lab/pharmacy families | `backend/app/models/user.py` (`UserRole`, VARCHAR-stored) | ✅ — **no IPD-ops role** |

Migration head at time of writing: **0068**. New IPD migrations start at
**0069**.

### 2.2 API gaps flagged (the "repo analysis" deliverable)

| # | Gap | Where it bites | Fix (phase) |
|---|---|---|---|
| G1 | `Admission` has no admission number, type (emergency/planned/transfer-in), source (OPD/ER/referral), payer mode, expected discharge date, attendant/next-of-kin, or discharge type (routine/LAMA/transferred/expired) | Front Desk can't run an admission desk; billing can't distinguish payer flows; no EDD → no capacity planning | Extend `admissions` — migration 0069 (P2) |
| G2 | No bed-assignment **history** — `transfer_admission` re-points `bed_id` in place | Per-day per-class room-rent accrual impossible; medico-legal "who was in bed X on date D" unanswerable | New `bed_assignments` table (P2) |
| G3 | No admission **request** pipeline — doctors can't advise admission from an encounter | Admissions bypass clinical authorization; no pre-admission queue for Front Desk | New `admission_requests` + doctor-portal action (P2) |
| G4 | `Bed` has no **bed class** / tariff linkage | Bed choice doesn't imply a rate; TPA eligibility by room class can't be enforced | `bed_class` on `Bed` + mapping to `billing_catalog` items (P2) |
| G5 | `cleaning` status exists but no housekeeping **task**/dispatch or turnaround KPI | Beds sit dirty; no accountability | `housekeeping_tasks` + board (P2) |
| G6 | Discharge is one status flip — no workflow, clearances, summary, or gate pass | Revenue leakage (uncleared bills), unsafe discharges, no NABH-format summary | Discharge state machine + HITL summary (P3) |
| G7 | No room-rent auto-accrual job | Billing desk hand-posts bed charges daily | APScheduler nightly accrual from `bed_assignments` (P3) |
| G8 | No pre-auth step at admission for cashless patients | TPA desk works after the fact; claim denials | Admission wizard step → existing E6 claim engine (P3) |
| G9 | Patient portal has no "my admission" surface | Patients/attendants phone the ward for bed/doctor/bill status | Patient-portal admission card (P3) |
| G10 | No census/occupancy/ALOS analytics endpoints | Operations flies blind on capacity | `/api/ipd/analytics/*` + Operations dashboard tiles (P3) |
| G11 | Doctor portal's IPD tab is **partially** rewired — the admission list reads the real table (Phase-0 rewire), but the patient-lookup path still reads the legacy in-memory `_IPD` seed (`routers/doctor_portal.py` §"IPD admission lookup") | Doctor canvas can show fictional admissions for real patients | Finish the rewire; retire `_IPD` to test fixtures (P2) |
| G12 | No OT theatres/bookings anywhere (OT portal is ⬜ planned) | Surgical admissions can't be scheduled | Slim OT slate inside IPD (P3); full OT portal stays a separate planned portal |
| G13 | **`/api/ipd/*` routes are gated with `get_optional_user`** — effectively unauthenticated (demo-mode choice from Phase 0) | Anyone with network access can admit/transfer/discharge; fails DPDP + NABH access-control expectations | Role-gate every route (`nurse`, `ipd_coordinator`, `front_desk` read, `admin`) **before Phase-2 code lands**; pilot blocker |

### 2.3 What we deliberately do **not** rebuild

- Nurse clinical workflows (vitals/MAR/SBAR/care plan) — the Nurse portal
  owns them; the IPD portal links into them.
- IPD billing math (accrual, packages, interim bills, claims) — Billing
  owns it; IPD posts events and reads clearance status.
- Patient master / registration — Front Desk + `patients.py` own it.
- A new shell/chrome — `StaffShell` + registry entry only.

### 2.4 Phase-1 verification checklist

- [x] Doctor-portal IPD read path (G11) — **verified 2026-07-02: partial**.
      List reads the real table; patient lookup still reads the `_IPD`
      seed. Finish rewire in Phase 2.
- [x] `transfer_admission` / `discharge_admission` bed release —
      **verified: correct**. Old bed → `cleaning` on transfer; discharge
      defaults to `cleaning` (`vacant` opt-in). Billing is **not**
      notified — confirms G2/G7.
- [x] `/api/ipd/*` authorization — **verified: `get_optional_user` on all
      routes** (no role gate). Logged as G13; hardening is a Phase-2
      pre-condition.
- [x] Inventory seeded wards/beds per hospital (demo data vs real bed map)
      — **resolved by D1**: reference bed map seeded via `seed.py::seed_ipd`;
      `bed_class` + `bed_class_tariffs` demo rows land with the Phase-2
      migrations (0072). The full per-hospital counts in D1 stay a
      follow-up seed-data pass, not a schema blocker.
- [x] Confirm Meilisearch patient search is reusable in the admission
      wizard — **verified 2026-07-03: corrected**. Front Desk patient
      search (`GET /api/front-desk/patients/search` →
      `front_desk_service.search_patients`) is a plain SQLAlchemy
      `ilike()` query on name/mobile, **not** Meilisearch-backed (Meilisearch
      in this repo only indexes doctors, `search_service.py`). It is
      already generic and reused as-is by Billing and Blood Bank, so it's
      directly reusable by the admit wizard — the doc's "Meilisearch"
      framing above (§3.1 Admissions desk) should read "Front Desk
      patient search" instead.

---

## 3. Target IPD ecosystem — feature definition

### 3.1 The IPD portal proper (`/ipd`, new staff surface)

| Module | Features |
|---|---|
| **Command centre (home)** | House-wide KPI row (occupancy %, vacant/cleaning/blocked beds, admissions today, expected discharges today/tomorrow, ALOS); ward-by-ward census grid; pending queues with ageing timers (admission requests, transfers, discharges in progress) |
| **Bed board** | Live board (upgrade of `/api/ipd/bed-board`): filter by hospital/ward/class/status; bed detail drawer (occupant, admission, day count, running bill link); block/unblock with reason; turnover pipeline view |
| **Admissions desk** | Admission-request queue (from doctors) → admit wizard: patient (Meilisearch or register-new via Front Desk API) → request/diagnosis → ward+class+bed pick → payer mode (self-pay / insurance / TPA-cashless → pre-auth step) → attendant details → DPDP consent capture (timestamp + policy version) → deposit/advance (billing) → print admission slip. Direct-admit path for emergencies (request auto-created retroactively) |
| **Transfers** | Ward↔ward / class↔class transfer with reason (clinical escalation ICU step-up/step-down, patient request, infection control); target-ward accept step; full `bed_assignments` history; billing class-change effective from transfer timestamp |
| **Discharge desk** | Milestone checklist per discharge: initiated (doctor) → summary drafted (AI) → summary signed (doctor HITL) → nursing clearance (meds returned, cannula out, education done) → pharmacy clearance (returns/credits) → lab clearance (no pending critical results) → billing clearance (final bill settled / TPA settlement letter) → **gate pass** printed → bed → `cleaning`. Discharge types: routine, LAMA/DAMA (with counselling record), transfer-out, expired (with death-certificate handoff) |
| **Housekeeping** | Turnover task queue per ward; mark in-progress/done; bed auto-flips `cleaning → vacant` on done; TAT KPI |
| **OT slate (slim, Phase 3)** | Theatre master + surgery bookings tied to an admission (date, theatre, surgeon, anaesthetist, status); feeds the doctor's rounding list and the discharge EDD. Full OT portal (pre-op checklist, anaesthesia record, CSSD) remains a separate planned portal |
| **Reports** | Midnight census, admission/discharge registers (date-ranged, exportable), occupancy & ALOS trends, LAMA rate, bed-turnover TAT |

### 3.2 RBAC

Reuse the VARCHAR-stored `UserRole` enum (no migration needed to add
values): add **`ipd_coordinator`** (full IPD portal) and
**`housekeeping`** (turnover queue only). Grant read/board access to
`front_desk`, `nurse`, `admin`; billing clearance actions stay behind
billing roles; discharge-summary sign stays behind `doctor`.

### 3.3 Data-model deltas (migrations 0069+, portable types only)

| Migration | Change |
|---|---|
| 0069 | Extend `admissions`: `admission_no` (unique per hospital, `RGY-IPD-YY-NNNNN`), `admission_type`, `admission_source`, `payer_mode`, `expected_discharge_at`, `attendant` (sa.JSON: name/relation/phone — minimal PII, DPDP-scoped), `discharge_type`, `discharge_notes` |
| 0070 | `bed_assignments` (admission_id, bed_id, bed_class snapshot, tariff_item_id snapshot, assigned_at, released_at, reason, assigned_by) — **every** admit/transfer writes one; discharge closes the open row |
| 0071 | `admission_requests` (patient_id, encounter_id?, requested_by doctor, urgency, preferred ward_type/class, provisional diagnosis, status requested/approved/admitted/cancelled/expired, decided_by) |
| 0072 | `Bed.bed_class` + `bed_class_tariffs` mapping (hospital_id, bed_class, billing_catalog item) |
| 0073 | `housekeeping_tasks` (bed_id, admission_id?, status, assigned_to?, started_at, completed_at) |
| 0074 (P3) | `discharge_workflows` (admission_id, state, EDD, per-clearance columns w/ actor+timestamp, gate_pass_no) + `discharge_summaries` (admission_id, ai_draft, final_text, status draft/accepted/rejected, signed_by, signed_at — **never auto-saved**, HITL hard rule 2) |
| 0075 (P3) | `ot_theatres`, `ot_bookings` (slim slate) |

### 3.4 API surface (extends `/api/ipd`, same router file family)

- `GET /api/ipd/dashboard` — command-centre aggregate
- `POST /api/ipd/admission-requests` (doctor) · `GET …` queue ·
  `PATCH …/{id}` approve/cancel
- `POST /api/ipd/admissions` — **extended** wizard payload (consent ref,
  payer mode, attendant, class); keeps backward compatibility for nurse
  flows
- `POST /api/ipd/admissions/{id}/transfer` — **extended**: reason,
  target-accept step, writes `bed_assignments`
- `POST /api/ipd/admissions/{id}/discharge/initiate|clearance|finalize`
  — replaces the one-shot discharge for staffed flows (one-shot stays for
  demo/emergency with `discharge_type` required)
- `POST /api/ipd/admissions/{id}/discharge-summary/draft` (SSE AI draft)
  · `POST …/sign` (HITL accept)
- `GET/POST /api/ipd/housekeeping/tasks` · `PATCH …/{id}`
- `GET /api/ipd/analytics/census|occupancy|alos`
- `GET/POST /api/ipd/ot/theatres|bookings` (P3)

Services: extend `ipd_service.py`; new `ipd_admission_service.py`,
`ipd_discharge_service.py`, `ipd_housekeeping_service.py`,
`ipd_analytics_service.py` (mirror the billing/lab decomposition).
Jobs: `ipd_room_rent_accrual` (nightly, from open `bed_assignments`),
`ipd_edd_reminder` (notify ward on EDD-tomorrow).

### 3.5 Frontend

- `frontend/app/(admin)/ipd/` — pages: `page.tsx` (command centre),
  `beds/`, `admissions/` (+ `admit` wizard), `transfers/`,
  `discharges/` (+ `[admissionId]` checklist), `housekeeping/`,
  `ot/` (P3), `reports/`.
- Registry entry in `lib/staff/registry.ts`: id `ipd`, accent
  **`fuchsia`** (unused; distinct from Nurse `pink` and Front Desk
  `violet`), roles `[ipd_coordinator, admin, front_desk (read), nurse
  (read)]`, grouped nav, hub tile; add `/ipd` to `SECTION_PORTALS` in
  `app/(admin)/layout.tsx`.
- All chrome/UX per `docs/portal-design-system.md` — `StaffShell`,
  `components/staff/kit.tsx` primitives, `PageTransition`, skeleton
  loading, i18n parity `t.ipd.*` in `en.ts` **and** `hi.ts`.

### 3.6 Compliance hooks (non-negotiable)

- Admission wizard captures **DPDP consent with timestamp + policy
  version** (existing consent plumbing) before persisting.
- Every ADT mutation flows through `AuditMiddleware` (models keep the
  no-explicit-audit convention).
- Discharge summary and any AI text pass the **HITL accept/reject gate**;
  drafts are never persisted as final.
- Attendant PII minimised (name/relation/phone only) and never logged.

---

## 4. Cross-portal impact analysis & upgrade plans

### 4.1 Front Desk portal — detailed upgrade plan (the biggest auxiliary change)

Today Front Desk is OPD-only (register, book, check-in, collect fee). It
becomes the **front door of IPD**:

| # | Change | Detail |
|---|---|---|
| FD1 | **Nav + registry**: new "Admissions" group in the front-desk nav tree | Items: Admission requests · Admit patient · Bed availability · Discharge & gate pass |
| FD2 | **Admission-request queue page** | Mirrors the IPD-portal queue, filtered to the receptionist's hospital (existing hospital-picker context slot); actions: start admit wizard, contact ward |
| FD3 | **Admit wizard** | Same wizard component as IPD portal (shared `components/ipd/AdmitWizard.tsx`), reusing Front Desk's patient search/registration and fee-collection patterns; deposit step posts to the existing billing advance endpoint |
| FD4 | **Bed-availability view** | Read-only bed board scoped by class — answers walk-in/phone enquiries ("is a private room free?") without calling the ward |
| FD5 | **Discharge & gate pass** | Shows discharges pending *billing* clearance; hands off to Billing desk; prints gate pass once the workflow reaches `cleared` |
| FD6 | **Backend** | Grant `front_desk` role on the relevant `/api/ipd/*` routes (board read, request read, admission create, gate-pass print) — thin re-exposure, no duplicate `/api/front-desk/ipd/*` surface |
| FD7 | **i18n** | `t.frontdesk.admissions.*` keys in en + hi |

### 4.2 Other portals

| Portal | Impact | Plan |
|---|---|---|
| **Doctor** | New "Advise admission" action on an OPD encounter (creates `admission_requests`); IPD rounding list rewired to real `/api/ipd` data (G11); **discharge-summary HITL sign** screen (reuses SOAP streaming/accept pattern); initiate-discharge + set-EDD actions | Phase 2 (advice, rewire) · Phase 3 (summary, EDD) |
| **Nurse** | Ward board gains transfer-accept and discharge-checklist tasks (nursing clearance); receives ADT notifications on inbound admits/transfers; no data-model change — new task types + board chips | Phase 2/3 |
| **Billing & Finance** | Consume `bed_assignments` for nightly room-rent auto-accrual (replaces hand-posting); expose a `billing-clearance` status per admission for the discharge machine; admission wizard deep-links to advance collection; pre-auth step drives the existing E6 claim lifecycle | Phase 3 (accrual, clearance) — account/claim engines unchanged |
| **Pharmacy** | Discharge clearance hook (returns/credits before final bill); discharge medications dispense lane flag; (ward-indent supply is out of scope — stays with Pharmacy roadmap) | Phase 3 |
| **Lab** | "Pending results for discharging patients" filter in the worklist (reads discharge queue); orders carry `admission_id` context where present | Phase 3 |
| **Patient portal** | "My admission" card: ward/bed, attending doctor, day count, deposit/interim-bill link, signed discharge summary (post-HITL only); caregiver acting-for aware | Phase 3 |
| **Operations dashboard** | New capacity tiles (occupancy, census, ALOS, pending discharges) fed by `/api/ipd/analytics/*` | Phase 3 |
| **Blood Bank / Inventory / HR** | Read-only linkage only (blood requests + issue already reference patients; nothing structural) | No change |
| **OT (planned portal)** | The slim slate (§3.1) is designed so the future OT portal takes ownership of `ot_*` tables without migration churn | Phase 3 seam |

---

## 5. Phase 1 — Discovery & repo analysis

**Goal:** everything in §2.4 verified, every §9 decision locked, UX
approved. **Duration guide: ~1 week.**

1. Run the §2.4 verification checklist; patch findings into this doc.
2. Collect stakeholder inputs (§9): real bed map per hospital, bed-class
   rate card, discharge-summary format, TPA pre-auth fields.
3. UX alignment: registry entry draft (accent `fuchsia`, nav tree, hub
   tile), low-fi flows for the admit wizard + discharge checklist against
   `portal-design-system.md` §12 checklist.
4. Freeze the migration plan (§3.3) and API contracts (§3.4).

**Exit criteria:** §2.4 all checked · §9 decisions recorded · design-doc
addendum committed · no code yet.

## 6. Phase 2 — Core IPD development & auxiliary updates

**Goal:** a patient can be advised, admitted, transferred and (one-shot)
discharged through real staffed workflows. **Duration guide: ~3–4 weeks.**

1. Migrations 0069–0073 + model extensions (G1–G5).
2. Services + routers: admission requests, extended admit/transfer,
   housekeeping, dashboard aggregate.
3. IPD portal frontend: command centre, bed board, admissions desk +
   wizard, transfers, housekeeping (registry entry, i18n en+hi).
4. Front Desk upgrade FD1–FD7.
5. Doctor portal: advise-admission action + IPD tab rewire (G11).
6. Nurse portal: transfer-accept chips.
7. Tests: pytest per service (≥ existing coverage gate), wizard/board
   component tests, i18n parity check.

**Exit criteria:** end-to-end demo — doctor advises → front desk admits
(consent + deposit) → nurse sees patient on ward board → transfer with
history → discharge returns bed via cleaning → housekeeping clears it.

## 7. Phase 3 — Integration & global feature alignment

**Goal:** the benchmarked "world-class" layer. **Duration guide: ~3–4 weeks.**

1. Migrations 0074–0075; discharge state machine + clearances + gate pass.
2. AI discharge summary (SSE draft from stay data → doctor HITL sign).
3. Billing: nightly room-rent accrual job + billing-clearance API; TPA
   pre-auth step in the admit wizard (E6 linkage).
4. Pharmacy/Lab clearance hooks; patient-portal admission card;
   Operations capacity tiles; EDD queues + reminder job.
5. Slim OT slate (theatres + bookings).
6. Optional (decision D6): WhatsApp attendant notifications on
   admit/transfer/discharge via the outbound queue.

**Exit criteria:** milestone-driven discharge fully gated · bed charges
accrue untouched by hand · pre-auth captured at admission · census/ALOS
live on Operations.

## 8. Phase 4 — Testing, pilot & deployment

**Duration guide: ~2 weeks + pilot window.**

1. **Test hardening:** full pytest suite (SQLite portability rule),
   coverage gate, `tsc --noEmit` + lint, i18n parity audit,
   `/audit-portal ipd` + `/audit-portal frontdesk`, `make docs-check`.
2. **Data migration rehearsal:** backfill `bed_assignments` open rows for
   any live admissions; assign bed classes to existing beds; generate
   admission numbers for open episodes.
3. **UAT scripts:** one per role (coordinator, front desk, doctor, nurse,
   housekeeping, billing) covering the §6/§7 exit-criteria journeys plus
   edge cases (LAMA, expired, cancelled admission, blocked bed, TPA
   denial).
4. **Pilot:** Kanpur, 2 wards (1 general + ICU), 2 weeks, daily KPI review
   (occupancy accuracy vs manual register, turnover TAT, discharge TAT).
5. **Rollout:** remaining Kanpur wards → Lucknow → Gorakhpur; enable the
   accrual job per hospital as each bed map is verified.
6. **Docs (post-landing, via `/doc-feature ipd`):** `backend/ARCHITECTURE.md`,
   `frontend/ARCHITECTURE.md`, `docs/portals.md`, `docs/domains/`,
   `docs/database_schema.md`, `CODE_DOCUMENTATION_REPORT.md`, changelog.

---

## 9. Stakeholder decisions — **LOCKED 2026-07-02** (author defaults for the MVP build; revisit only with real operational data)

| # | Decision | Locked choice | Rationale |
|---|---|---|---|
| D1 | Real bed map | **Build against a realistic reference bed map** (per hospital: General ×30, Semi-private ×12, Private ×8, ICU ×8, HDU ×4, Maternity ×6, Pediatric ×6) seeded via script; swap in the true map per hospital during Phase-4 rehearsal — a seed-data change, not a code change | Unblocks the build; bed maps are data, not schema |
| D2 | Bed-class rate card | **Reference rates in `billing_catalog`** (Gen ₹1,500 / Semi ₹2,500 / Pvt ₹4,000 / HDU ₹6,000 / ICU ₹8,500 per day, paise-ledger) per hospital; finance replaces values in the existing tariff-config UI | Tariff engine (E1) already supports per-hospital items — no new mechanism |
| D3 | Discharge-summary template | **NABH-standard section set**: Patient & admission identifiers · Presenting complaints · Significant findings · Diagnosis (admission + final, ICD-10 free-text) · Investigations summary · Procedures · Hospital course · Condition at discharge · Discharge medications · Follow-up advice & red-flag warnings (bilingual) · Signatures | The NABH 5th-ed. medical-record standard defines this list; hospital letterhead is a print-layout swap |
| D4 | TPA pre-auth fields | **Generic pre-auth capture**: payer/TPA (from E6 payer master) · policy no. · member ID · sum insured / est. cost · pre-auth no. + approved amount + validity · document upload ref. Per-TPA quirks stay in the claim's JSON payload (E6 pattern) | Covers every Indian TPA's common denominator without per-TPA schemas |
| D5 | Who admits? | **Both**: shared `AdmitWizard` used by IPD coordinators and Front Desk; new `ipd_coordinator` + `housekeeping` roles | Kanpur/Lucknow have admission desks; Gorakhpur front desk doubles up — one wizard serves all three |
| D6 | WhatsApp attendant updates | **Yes, Phase 3, behind `IPD_WHATSAPP_UPDATES` flag** — admit confirmation, transfer notice, discharge-ready notice to the consented attendant number | Outbound queue is live; consent captured at admission; a demo-differentiator for leadership |
| D7 | ABDM/FHIR | **Deferred** — `bed_assignments` event design keeps HL7-ADT/FHIR-Encounter mapping trivial; revisit when ABDM linkage is prioritised platform-wide | No revenue dependency today; seam preserved |
| D8 | OT depth | **Slim slate** (theatres + bookings inside IPD, Phase 3); full OT portal remains separate | Keeps IPD MVP shippable; `ot_*` tables designed for clean handover |

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| Nurse-portal flows regress when admission/transfer semantics extend | Backward-compatible payloads; nurse endpoints untouched in P2; regression tests on `/api/nurse/*` |
| Room-rent accrual double-charges alongside manual billing-desk posting | Accrual job flag per hospital; reconciliation report during pilot; manual posting locked once flag is on |
| Discharge gates block genuinely urgent discharges | LAMA/emergency override path with reason + audit; admin unlock |
| Bed-map data quality (real world ≠ seed) | Phase-4 rehearsal step; per-hospital enablement |
| Scope creep toward full OT/CSSD | D8 locked; OT tables designed as a seam, not a portal |

---

## 11. File-level work breakdown (implementation appendix)

Every file the build touches, per workstream. New files marked **N**,
modified **M**. Conventions: router→service→model→schema pattern,
services raise domain exceptions (no FastAPI imports), portable ORM types,
i18n parity, HITL for all AI output.

### 11.1 Workstream A — ADT hardening & data model (Phase 2, backend)

| File | N/M | Change |
|---|---|---|
| `backend/app/models/ipd.py` | M | Extend `Admission` (G1 columns); add `BedClass` enum + `Bed.bed_class`; new `BedAssignment`, `AdmissionRequest`, `HousekeepingTask`, `BedClassTariff` models |
| `backend/alembic/versions/0069–0073_*.py` | N | Migrations per §3.3 (booleans via `sa.text("true")`) |
| `backend/app/schemas/ipd.py` | N/M | Pydantic request/response sets for the new payloads |
| `backend/app/routers/ipd_admissions.py` | M | **G13: replace `get_optional_user` with role guards on every route**; extend admit/transfer payloads; mount new sub-routes |
| `backend/app/services/ipd_service.py` | M | Admit/transfer/discharge write `bed_assignments`; admission-number generator (`RGY-IPD-YY-NNNNN`, per-hospital sequence) |
| `backend/app/services/ipd_admission_service.py` | N | Admission-request lifecycle + admit-wizard orchestration (consent ref → admission → billing account + advance deep-link) |
| `backend/app/services/ipd_housekeeping_service.py` | N | Turnover task dispatch on bed release; complete → bed `vacant`; TAT calc |
| `backend/app/services/ipd_analytics_service.py` | N | Census / occupancy / ALOS aggregates (`GET /api/ipd/dashboard`, `/analytics/*`) |
| `backend/tests/test_ipd_*.py` | N | Service + router tests incl. auth-negative tests for G13 |

### 11.2 Workstream B — IPD portal frontend (Phase 2)

| File | N/M | Change |
|---|---|---|
| `frontend/lib/staff/registry.ts` | M | `ipd` entry: accent `fuchsia`, roles, grouped nav (Command centre · Bed board · Admissions · Transfers · Discharges · Housekeeping · Reports), hub tile |
| `frontend/app/(admin)/layout.tsx` | M | Add `/ipd` to `SECTION_PORTALS` |
| `frontend/app/(admin)/ipd/{page,beds,admissions,admissions/admit,transfers,discharges,housekeeping,reports}/…` | N | Pages per §3.5; `StaffShell` chrome, `kit.tsx` primitives, skeletons |
| `frontend/components/ipd/{AdmitWizard,BedBoard,DischargeChecklist,TransferDialog}.tsx` | N | Shared components (AdmitWizard reused by Front Desk) |
| `frontend/lib/api/ipd.ts` + `lib/hooks/useIpd*.ts` | N | Typed client + TanStack Query hooks (hospital-scoped cache keys) |
| `frontend/lib/i18n/{en,hi}.ts` | M | `t.ipd.*` full tree, 1:1 parity |
| `frontend/mocks/handlers/ipd.ts` | N | MSW handlers for offline/demo mode |

### 11.3 Workstream C — Front Desk upgrade (Phase 2, FD1–FD7)

| File | N/M | Change |
|---|---|---|
| `frontend/lib/staff/registry.ts` | M | "Admissions" nav group under `frontdesk` (requests · admit · bed availability · discharge/gate pass) |
| `frontend/app/(frontdesk)/frontdesk/admissions/{page,admit,beds,discharge}/…` | N | Pages composing the shared `components/ipd/*` pieces with front-desk patient search + fee patterns |
| `backend/app/routers/ipd_admissions.py` | M | `front_desk` in the role allow-list for board read / request read / admission create / gate-pass print |
| `frontend/lib/i18n/{en,hi}.ts` | M | `t.frontdesk.admissions.*` |

### 11.4 Workstream D — Doctor portal (Phase 2 + 3)

| File | N/M | Change |
|---|---|---|
| `backend/app/routers/doctor_portal.py` | M | Finish G11: patient-lookup path reads `ipd_service` (retire `_IPD` seed to test fixtures); new "advise admission" endpoint → `admission_requests`; P3: set-EDD, initiate-discharge |
| `frontend/components/doctor/ipd/{IPDPatientList,IPDCanvas}.tsx` | M | Consume real admission ids; admission-request CTA from encounter canvas; P3: EDD field + discharge-initiate action |
| `backend/app/services/ipd_discharge_service.py` (P3) | N | Discharge state machine + clearance gates + gate-pass numbering |
| `backend/app/ai/…` + discharge-summary SSE route (P3) | N | Draft-from-stay-data prompt via `get_llm_client()`; **HITL sign endpoint persists only accepted text** |
| `frontend/app/(doctor)/doctor/ipd/[admissionId]/discharge/…` (P3) | N | Streaming draft + accept/edit/reject screen (reuses SOAP HITL pattern) |

### 11.5 Workstream E — Billing, Pharmacy, Lab hooks (Phase 3)

| File | N/M | Change |
|---|---|---|
| `backend/app/tasks/ipd_room_rent_accrual.py` | N | Nightly APScheduler job: open `bed_assignments` × `bed_class_tariffs` → accrual lines on the IPD account; per-hospital enable flag |
| `backend/app/services/billing/portal_service.py` | M | `billing-clearance` status read per admission (settled / TPA letter) for the discharge machine |
| `backend/app/services/billing/claim_service.py` | M | Pre-auth create from admit wizard (D4 fields into claim payload) |
| `backend/app/routers/pharmacy.py` + service | M | Discharge-clearance check (pending returns/credits) + discharge-meds lane flag |
| `backend/app/routers/lab_portal.py` + service | M | "Pending results for discharging patients" worklist filter; `admission_id` on order context |

### 11.6 Workstream F — Patient portal, Operations, WhatsApp (Phase 3)

| File | N/M | Change |
|---|---|---|
| `frontend/components/patient/AdmissionCard.tsx` + `(portal)/portal/admission/…` | N | "My admission" card (caregiver acting-for aware); signed summary download only post-HITL |
| `backend/app/routers/patients.py` | M | Self-scoped admission read endpoint |
| `backend/app/services/operations_service.py` + admin dashboard page | M | Capacity tiles from `ipd_analytics_service` |
| `backend/app/services/whatsapp_outbound_service.py` (+ templates) | M | D6 attendant notifications behind `IPD_WHATSAPP_UPDATES` (consented numbers only) |
| `backend/app/config.py` + `.env.example` | M | New flags: `IPD_ACCRUAL_ENABLED_HOSPITALS`, `IPD_WHATSAPP_UPDATES` |

Sequencing inside Phase 2: **A → B → C → D** (C and D can run in
parallel once A's contracts are merged). Phase 3: **D(P3) + E → F**.

---

*Owner: product + full-stack. Built against migration head 0068; renumber
§3.3 if other work lands first. Leadership-facing MVP narrative + Q&A:
[`ipd-mvp-leadership-pack.md`](./ipd-mvp-leadership-pack.md). After each
phase lands, run `/doc-feature ipd` — do not hand-edit the scoped
architecture docs from this proposal.*

# Backend Architecture

Deep reference for the FastAPI service. Read on demand. For the
auto-loaded rules see [`backend/CLAUDE.md`](./CLAUDE.md). For the
delivery state + full API tables see the modular docs set — index at
[`../docs/README.md`](../docs/README.md).

---

## 1. Lifespan & startup contract

`main.py` runs this sequence inside the FastAPI `lifespan` context:

1. Configure `structlog` — pretty console in dev, JSON elsewhere.
2. `SELECT 1` against the DB — **fatal if it fails**.
3. Ping Redis — non-fatal; degrade to `_MemoryRedis`.
4. Start APScheduler (`AsyncIOScheduler`).
5. Yield → app accepts traffic.
6. Shutdown: stop scheduler, dispose engine, log clean exit.

Why this order: the DB is a hard dependency, Redis isn't. The scheduler
must start after the DB ping because the only job today (metrics jitter)
queries `operations_metric`.

---

## 2. Middleware stack

Order matters because they share a `request_id` for log↔audit correlation.
Wired in `main.py`:

```python
app.add_middleware(ConsentMiddleware)     # outermost — blocks unauth'd PHI access
app.add_middleware(AuditMiddleware)       # writes audit row for /api/patients/*
app.add_middleware(RequestIDMiddleware)   # innermost — stamps every request
app.add_middleware(CORSMiddleware, ...)
```

| Middleware | Activates for | Behaviour |
|---|---|---|
| `RequestIDMiddleware` | Every request | Stamps UUID, exposes as `X-Request-ID`, attaches via `structlog.contextvars` |
| `AuditMiddleware`     | `/api/patients/*` only | Writes append-only `audit_logs` row. Best-effort — failure logs warning, never blocks |
| `ConsentMiddleware`   | `/api/patients/{id}/...` only | Checks active `medical_care` consent. **Fail-open** on lookup errors |

The caregiver subsystem has its own audit table (`caregiver_audit_log`)
written via `caregiver_service.write_audit()` — intentionally separate
because the rows carry DPDP-§8(6)-specific fields.

---

## 3. Authentication

Two distinct sign-in flows produce the same JWT shape:

| Flow | Route | Payload |
|---|---|---|
| Patient (mobile + password → OTP) | `POST /api/auth/patient/login` → `/otp/verify` | `{sub, role: "patient", patient_id}` |
| Staff (username + password) | `POST /api/auth/staff/login` | `{sub, role: "doctor"\|"admin"\|"pharmacist"\|"nurse", doctor_id?}` |

JWT carries access (24h) + refresh (30d). Refresh tokens are allow-listed
in Redis; logout blacklists them.

### Dependency hierarchy

```
get_current_user        ← any signed-in user
└── get_current_patient ← must be patient role + have patient_id claim
    └── get_active_patient_id ← resolves X-Acting-For for caregiver context
get_current_doctor      ← must be doctor role + have doctor_id claim
get_current_admin       ← must be admin OR doctor role
```

`get_active_patient_id` is **the key dependency** for the caregiver
subsystem. Header missing → returns `user.patient_id` from JWT. Header
present → validates active caregiver relationship → returns dependent's
UUID. Tampered header → 403.

### "Oldest Patient wins" pattern (post-0010 hotfix)

`auth_service` resolves a User's self-Patient row with:

```python
patient = (
    await db.execute(
        select(Patient)
        .where(Patient.user_id == user.id)
        .order_by(Patient.created_at.asc())
        .limit(1)
    )
).scalars().first()
```

Necessary because a caregiver's `User` can legitimately have multiple
`Patient` rows (self + dependents that share their phone). The oldest
is always the self-Patient because dependents are created later. See
the 0010 data-leak hotfix entry in [`docs/changelog.md`](../docs/changelog.md)
for the full root-cause.

---

## 4. Routers (mounted in `main.py`)

<!-- Count deliberately dropped 2026-07-07 (ADR 0008): a hard number here was
     stale within weeks (claimed 37; disk had 49). `ls backend/app/routers/`
     is the source of truth. Table below may lag the newest routers
     (whatsapp, ot, ipd, voice era) — Not Verified row-by-row this pass. -->

| File | Prefix | Purpose |
|---|---|---|
| `health.py`          | `/api` | Health / live / ready probes |
| `auth.py`            | `/api/auth` | Patient + staff sign-in, OTP, refresh, logout |
| `patients.py`        | `/api/patients` | `/me/*` + legacy `/{patient_id}/*` |
| `doctors.py`         | `/api/doctors` | Public directory + search + per-doctor queue + `/{id}/sessions` OPD/Teleconsult availability (M19.9-P2B) |
| `doctor_portal.py`   | `/api/doctor` | 60+ endpoints — queue, canvas, notes, prescriptions, IPD, schedule (real-DB M19.9-P1), availability editor (`/me/availability/*` M19.9-P2A), live OPD queue orchestrator (`/me/queue/*` M19.9-P2C), AI, templates |
| `specialties.py`     | `/api/specialties` | Public list + detail |
| `hospitals.py`       | `/api/hospitals` | Public list + detail |
| `appointments.py`    | `/api/appointments` | Slots, booking, cancel + `POST /opd` token booking (M19.9-P2B) + `GET /{id}/tracker` live snapshot (M19.9-P2D) + `POST /slot` guest-or-auth Teleconsult booking + `POST /identify` (OTP→patient roster, M19.9-FIX6). `/opd` + `/slot` are caregiver-aware (X-Acting-For) and run the booking guard (overlap / no-show / active-cap → 409) |
| `records.py`         | `/api/records` | Generic health record + report fetch |
| `aria.py`            | `/api/aria` | Chat, STT, TTS, booking flow |
| `operations.py`      | `/api/operations` | Combined `/dashboard` command-centre payload (metrics + alerts + department loads + cross-facility network band, frontend wire shape) + per-resource metrics / alerts / department-load / stats / facilities |
| `grievance.py`       | `/api/grievance` | Public submit + admin queue |
| `lab_reports.py`     | `/api/lab-reports` | Patient list / detail / trending / mark-viewed + `patient/{id}/orders` live tracker feed |
| `prescriptions.py`   | `/api/prescriptions` | Patient list / detail / refill request |
| `billing.py`         | `/api/billing` | Invoice list / detail / summary |
| `notifications.py`   | `/api/notifications` | List / unread-count / mark read |
| `pharmacy.py`        | `/api/pharmacy` | 3-lane queue, dispensing state machine, validation pipeline, emergency, inventory, substitution, counter-display, audit (B1–B4 MVP). See §12 below. |
| `caregivers.py`      | `/api/caregiver` | Profile + dependents + relationships + consent OTP |
| `sessions.py`        | `/api/sessions` | M19.9-P2D — `GET /{id}/stream` SSE of live OPD queue events (no-auth, non-PII; native `EventSource`) |
| `front_desk.py`      | `/api/front-desk` | M19.10 — Reception portal (role `front_desk`/`admin`): `GET /today` (dashboard), patients `GET /patients`·`GET /patients/search`·`POST /patients` (no-OTP register), booking `POST /book/opd`·`POST /book/slot` (`is_walk_in` override → `overlap_warning`), check-in `GET /checkin`·`POST /checkin/{id}` (idempotent), billing `GET /billing`·`POST /billing/collect` (idempotent consult-fee invoice)·`GET /billing/invoice/{id}` |
| `billing_config.py`  | `/api/billing/config` | **Billing E2** (role `admin`/`finance`) — tariff master, rate plans, payers, packages catalogue + price resolver |
| `billing_portal.py`  | `/api/billing` | **Billing E3–E5** (role `cashier`/`billing_exec`/`finance`/`admin`) — billing desk: accounts, charges, counter collection + receipt, discounts/refunds, day-close, IPD running bills + advances + discharge settlement |
| `billing_claims.py`  | `/api/billing/claims` | **Billing E6** — insurance/TPA cashless claims: eligibility → preauth → submitted → queried → approved → settled\|denied, with event history + co-pay (NHCX-shaped) |
| `lab_portal.py`      | `/api/lab` | **Lab L1–L3** (role `admin`, `get_optional_user`) — worklist, collection, accession, result entry, validation/sign-out, QC (Levey-Jennings + Westgard), reagents, home-collections, histopath, AI interpretation, metrics, public `/display`, audit |
| `ipd_admissions.py`  | `/api/ipd` | **Nurse/IPD P0** (`get_optional_user`) — wards, beds, bed-board, admissions (admit/transfer/discharge). The in-patient source of truth shared by nurse / doctor / billing |
| `nurse_portal.py`    | `/api/nurse` | **Nurse P1–P4** (`get_optional_user`) — dashboard ward board + vitals (P1), tasks + SBAR handover + AI draft (P2), MAR `/mar` (P3), care-plan / intake-output / escalations (P4) |
| `blood_bank.py`      | `/api/blood-bank` | **Blood Bank Phases 0–3b** (role `blood_bank_technician`/`blood_bank_officer`/`admin` via shell guard; `get_optional_user`) — donors (register/search/defer), donations + component separation, self-contained ABO+TTI screening with officer HITL release, FEFO inventory + discard, clinical loop (requests → reserve compatible → crossmatch HITL → issue + billing charge → transfusion → haemovigilance), analytics + alerts + CSV exports, donation camps. Public `GET /public/availability` (no PII) + caregiver-aware patient `GET /me/{card,requests}`. See §13 below. |
| `credentialing.py`   | `/api/hr/credentialing` | **HR P3.S1 (moat)** (role `hr_manager`/`admin`) — privilege catalogue, credentialing dossiers (verify/reject HITL), privilege grants (grant/deny/revoke; grant gated on a current verified record). ESS reads on `employee.py`. See §14 |
| `rostering.py`       | `/api/hr/rostering` | **HR P3.S2** (role `hr_manager`/`admin`) — staffing requirements + ward assignment + per-shift skill-mix safety report (`safe`/`understaffed`/`unsafe`, unsafe = required privilege not on duty) |
| `duty.py`            | `/api/hr/oncall` + `/api/hr/cme` | **HR P3.S3** (role `hr_manager`/`admin`) — on-call rota (primary/backup/specialist) + CME/CPD credit log + renewal-eligibility summary (two routers in one module) |
| `locum.py`           | `/api/hr/locum` | **HR P3.S4** (role `hr_manager`/`admin`) — locum engagement lifecycle (activate gated on verified credentialing) + per-session pay (paise) + payable roll-up |
| `recruitment.py`     | `/api/hr/recruitment` | **HR Phase 2** (role `hr_manager`/`admin`) — job requisitions + candidates; **AI résumé parsing** drafts fields under a HITL accept/reject gate |
| `hr_copilot.py`      | `/api/hr/copilot` | **HR Phase 2** (role `hr_manager`/`admin`) — advisory, read-only AI assistant over HR context (no mutations, so no HITL gate) |
| `performance.py`     | `/api/hr/performance` + `/api/employee/me/appraisals` | **HR Phase 2 (PMS)** — appraisal cycles + self→manager review with an **AI summary HITL** gate; ESS self-review |
| `training.py`        | `/api/hr/training` + `/api/employee/me/training` | **HR Phase 2 (L&D)** — course catalogue → sessions → nominate → complete (computed expiry); feeds NABH `HRM.TRAINING`; ESS records |
| `onboarding.py`      | `/api/hr/onboarding` | **HR Phase 2** (role `hr_manager`/`admin`) — pre-join checklist + doc-verification gate; completion **creates the Employee** |
| `reimbursement.py`   | `/api/hr/reimbursements` + `/api/employee/me/reimbursements` | **HR Phase 2** — ESS expense claims → HR approve (full/reduced)/reject/pay (paise) |
| `loan.py`            | `/api/hr/loans` + `/api/employee/me/loans` | **HR Phase 2** — ESS loan request → HR approve (flat-interest EMI)/disburse (schedule)/repay/close (paise) |
| `exit_.py`           | `/api/hr/exits` | **HR Phase 2 capstone** (role `hr_manager`/`admin`) — clearance + FnF that **auto-pulls** loans + reimbursements → marks Employee `exited` |
| `attrition.py`       | `/api/hr/attrition` | **HR Phase 2** (role `hr_manager`/`admin`) — heuristic flight-risk scan + LLM briefing + **AI retention-action HITL** (acknowledge/dismiss) |
| `inventory_portal.py`| `/api/inventory` | **Inventory portal Phases 1–6** (roles `inventory_manager`/`store_keeper`/`procurement_officer`/`admin`; reads `get_optional_user`, writes `get_current_inventory_staff`) — general (non-drug) supply chain: item master + store hierarchy + batch stock/dashboard (P1); vendors + GRN with GS1 scan-to-fill (P2); indents → FEFO inter-store transfers + cycle counts (P3); requisitions → POs (SoD) → receive-against-PO → vendor returns (P4); tiered expiry report + recall trace/quarantine + cold-chain & controlled registers (P5); analytics + CSV exports + **AI demand-forecast HITL** (P6). See §15 below. |
| `voice.py`           | `/api/voice` | **Aria-Voice Command Centre (Phases 1–3)** — internal call-ingest (shared-secret `X-Voice-Ingest-Secret`, idempotent on `call_sid`): `POST /calls/start` · `/calls/{sid}/turn` · `/calls/{sid}/end` · `/health/heartbeat`; role-gated reads (`command_centre`/`admin`): `GET /calls` (filters), `/calls/{id}` (transcript + analytics), `/analytics/overview` (KPIs + series), `/health` (alerts), `/live` + `/live/stream` (SSE, JWT via `?token=`). See §16 below. |
| `feedback.py`        | `/api/feedback` | **Feedback ecosystem (Phases 0–5)** — five routers in one file: `admin_router` `/api/feedback/admin/*` (`get_current_admin` — question bank, templates + **i18n-parity publish gate**, trigger rules, manual event fire, service edges, k-anon pulse/scorecard summaries, 360 review slates + HITL synthesis); `public_router` (tokenised survey `GET/POST /invitations/{token}` — **no login, single-use token is the capability**; caregiver-aware patient list `/portal/invitations`); `employee_router` `/api/feedback/employee/*` (ESS pending surveys, colleagues, recognition, my-360 with anonymity floors); `doctor_router` `/api/feedback/doctor/*` (ops-flags, monthly digest); `xm_router` `/api/feedback/xm/*` (`leadership_analytics`/`admin` — overview, department matrix, themes, recovery queue). Index: `docs/domains/feedback.md`. |

Full endpoint tables: [`docs/api_reference.md`](../docs/api_reference.md).
Router-writing conventions: [`backend/app/routers/CLAUDE.md`](./app/routers/CLAUDE.md).

---

## 5. Services

<!-- Count deliberately dropped 2026-07-07 (ADR 0008): claimed 69; disk had
     96. `ls backend/app/services/` is the source of truth. -->

The table covers the flat `app/services/*.py` set plus the
`app/services/billing/` package. Lab and billing clusters are summarised
at the end of the table rather than enumerated row-by-row.

| File | Owns |
|---|---|
| `auth_service.py`           | Patient + staff sign-in, JWT issue, OTP cache, password rotation |
| `patient_service.py`        | Dashboard composition, vitals/meds/appointments queries, profile update with consent stamping |
| `appointment_service.py`    | Slot availability, double-booking prevention, status machine |
| `doctor_service.py`         | Public doctor list/search, doctor profile assembly |
| `caregiver_service.py`      | Relationship CRUD, OTP cache (in-process + asyncio lock), audit write, permission helper |
| `aria_service.py`           | LangGraph orchestrator entry point, session management, voice pipeline |
| `health_insights_service.py`| LangGraph `gather → score → summarise` pipeline runner |
| `lab_report_service.py`     | List/detail/trending/AI summary |
| `prescription_service.py`   | List/detail/refill, legacy refill-queue handlers |
| `billing_service.py`        | Invoice list/detail, summary aggregation, payment recording |
| `notification_service.py`   | Multi-channel notification creation + read tracking |
| `operations_service.py`     | Metrics card assembly, alert prioritisation, facility metadata + combined dashboard composition (ORM→wire mapping, cross-facility network band) |
| `record_service.py`         | Generic health record + report fetch |
| `search_service.py`         | Meilisearch indexing + querying |
| `pharmacy_service.py`       | 3-lane queue + priority scoring + FEFO + dispensing state machine + auto-invoice + auto-token + patient tracking + emergency creation + inventory summary/alerts/search + purchase requests + substitution suggestion/proposal/approval + counter-display + audit-log query. ~1800 LOC — the largest service. |
| `pharmacy_validation.py`    | 6-check validation pipeline (schema → drug-catalogue → safe-quantity → duplicate → drug-drug interaction → patient profile). Persists JSON findings to `prescription_fulfillments.validation_findings`. |
| `doctor_service.py`         | Public doctor list/search/profile + the doctor-portal schedule. `get_my_schedule` is **availability-driven** (M19.9-FIX): resolves `doctor_availability` windows per weekday (+overrides), overlays `opd_session` token counters + Teleconsult `slots`, returns OPD/Teleconsult separated. Plus slot block/unblock + range-block (M19.9-P1). |
| `doctor_availability_service.py` | M19.9-P2A — doctor weekly availability template + overrides: CRUD, non-overlap validation (across OPD/Teleconsult), capacity-shrink guard, delete-with-bookings block. |
| `opd_booking_service.py`    | M19.9-P2B — `list_doctor_sessions` (OPD sessions + per-day Teleconsult counts) + `book_opd_token` (atomic token issuance under `SELECT … FOR UPDATE`, capacity-guard 409, ETA compute, guest find-or-create). |
| `opd_session_service.py`    | M19.9-P2B — OPD session materialisation: `ensure_sessions_materialised` (on-demand per-doctor top-up) + `materialise_all` (nightly sweep). Applies availability overrides; idempotent on `(doctor, date, start_time)`. |
| `doctor_queue_service.py`   | M19.9-P2C — live OPD queue state machine: `get_today_queue`, `call_next` (SCHEDULED→ACTIVE), `complete_current`, `skip_current` (no-show, no avg count), `add_walk_in` (only over-cap path), `update_capacity` (reject below issued) + `_recompute_etas` (live-clock ETA refresh) + `keepalive_recompute_active` (P2D periodic re-anchor). Publishes queue events (P2D). |
| `queue_events.py`           | M19.9-P2D — in-process async pub/sub broker keyed by `session_id` (`publish` / `publish_many` / `subscribe`). Powers the patient-tracker SSE fan-out; single-worker, Redis-pluggable. |
| `opd_tracker_service.py`    | M19.9-P2D — `get_tracker_snapshot`: one-shot live position/ETA/now-serving for an OPD token (backs `GET /appointments/{id}/tracker`). |
| `doctor_analytics_service.py` | M19.9-P2E — `recompute_for_doctor`: rolling-50 consultation-time average (Python duration calc, no-show-excluded), persisted to `doctor_analytics`. Fired synchronously from `complete_current`; cold-start gate applied by the reader. |
| `teleconsult_slot_service.py` | M19.9-FIX2 — Teleconsult mirror of `opd_session_service`: materialises `Slot` rows from TELECONSULT availability rules at the declared duration, removes stale free slots outside declared windows. Wired into the schedule GET + nightly sweep. |
| `booking_guard.py`          | M19.9-FIX6 — `assert_can_book`: single gate for every booking path → overlap (same-date window clash, any doctor/mode) → no-show soft-block (≥3/7d) → active cap (≤3 upcoming/7d). Walk-ins bypass + return `overlap_warning`. Distinct domain errors → 409. |
| `booking_identity.py`       | M19.9-FIX6 — OTP-verified guest identity: `verify_and_roster` (verify OTP + return patient roster + set 5-min verified flag), `is_phone_verified`, `resolve_online_patient` (existing roster patient or new name+DOB → claimable profile). |
| `front_desk_service.py`     | M19.10 — Reception aggregates + actions: `today_overview` (dashboard counts + per-doctor strip), `roster_by_phone` / `search_patients` / `register_patient` (no-OTP), `book_opd` / `book_slot` (delegate to OPD/slot booking with `is_walk_in` override), `checkin_board` / `check_in` (idempotent arrival stamp), `billing_board` / `collect_fee` (idempotent paid-invoice creation via `invoices.appointment_id`) / `get_invoice`. Raises domain errors; never imports FastAPI. |

| `billing/money.py`          | **Billing E1** — paise helpers, `formatINR` edge formatting |
| `billing/tariff_service.py` | **Billing E2** — tariff master, rate plans, payers, price resolver |
| `billing/account_service.py`| **Billing E3** — `BillingAccount` + `Charge` accrual ledger, consolidated charge writer (front-desk + pharmacy reroute here) |
| `billing/portal_service.py` | **Billing E4** — billing desk: dashboard, accounts, counter collection + receipt, discounts (role-limited) + refunds, day-close |
| `billing/package_service.py`| **Billing E5** — IPD packages + package items, advances, discharge settlement |
| `billing/claim_service.py`  | **Billing E6** — insurance/TPA claim state machine + event history; settlement posts an `insurance` payment |
| `lab_order_service.py`      | **Lab L1** — order lifecycle, collection, accession, worklist |
| `lab_result_service.py`     | **Lab L1–L2** — result entry, validation/sign-out (HITL release), report assembly |
| `lab_analyzer_service.py`   | **Lab L2** — analyzer simulator feed |
| `lab_interpretation_graph.py` / `lab_summary.py` | **Lab L2** — LangGraph AI result interpretation (HITL edit surface) |
| `lab_qc_service.py` / `lab_westgard.py` / `lab_reference.py` | **Lab L3-A** — QC: Levey-Jennings plots, Westgard rule evaluation, reference ranges |
| `lab_reagent_service.py`    | **Lab L3-B** — reagent lot traceability + alerts |
| `lab_histopath_service.py`  | **Lab L3-E** — anatomic-pathology / cytology case workflow |
| `ipd_service.py`            | **Nurse/IPD P0** — ward/bed/admission lifecycle (admit/transfer/discharge), bed-occupancy invariant, bed board. The shared in-patient source of truth |
| `nurse_service.py`          | **Nurse P1** — ward-board dashboard aggregation, ward-type vitals cadence (overdue), `record_vitals` (BP parse, °F→C, `recorded_by=nurse`) |
| `nurse_task_service.py`     | **Nurse P2** — nursing-task state machine; SBAR handover draft/submit/acknowledge; HITL `ai_draft_handover` grounded in the ward census |
| `nurse_mar_service.py`      | **Nurse P3** — MAR: frequency parser → idempotent (tz-safe) dose schedule, ward-wide "meds due", `record_administration` (given/held/missed, reason-gated) |
| `nurse_chart_service.py`    | **Nurse P4** — care-plan CRUD; intake/output running balance; escalation raise/ack with server-side NEWS2 severity auto-grading |
| `blood_donor_service.py`    | **Blood Bank** — donor registry CRUD, deferral register, donation-eligibility verdict (age / weight / 90d-male·120d-female interval), patient donor card |
| `blood_inventory_service.py`| **Blood Bank** — donations + pre-donation vitals, component separation (component-specific shelf life → expiry), self-contained ABO+TTI screening with officer HITL release (reactive can never release), FEFO unit list + lazy expiry sweep + discard, dashboard metrics |
| `blood_request_service.py`  | **Blood Bank** — clinical transfusion loop: ABO/Rh compatibility matrix (red-cell vs plasma vs platelet), reserve, crossmatch entry + officer HITL review, issue (+ `ChargeSource.blood_bank` charge in paise), bedside transfusion state machine, adverse-reaction (haemovigilance) |
| `blood_analytics_service.py`| **Blood Bank** — read-only analytics (collection-vs-demand, wastage, vein-to-issue TAT, retention, distributions, daily trend), operational alerts (low stock / expiring / recall), public availability, eRaktKosh/NABH CSV exports |
| `blood_camp_service.py`     | **Blood Bank** — donation-camp CRUD + aggregated stats (donations / distinct donors / units-collected vs target) from `camp_id`-linked donations |
| `inventory_portal_service.py`     | **Inventory P1** — item master CRUD, store hierarchy, batch-as-atomic-unit on-hand roll-up (single source of truth), stock-status derivation, dashboard KPIs + grouped at-risk alerts, FEFO batch listing |
| `inventory_procurement_service.py`| **Inventory P2** — vendor master CRUD; goods receipt (GRN) upserting a `SupplyBatch` per line (top-up + re-activate), PO-linked receiving bumps PO status; GS1 (DataMatrix/GS1-128) parse for scan-to-fill |
| `inventory_movement_service.py`   | **Inventory P3** — shared FEFO transfer engine (batch identity preserved across stores); indent lifecycle raise→approve(SoD)→issue(partial); cycle count open→count→complete (variance write-back) |
| `inventory_purchasing_service.py` | **Inventory P4** — reorder suggestions (open-PO suppression); PO lifecycle create→approve(SoD)→send→cancel; requisition approve→convert→PO; vendor returns (specific/FEFO decrement) |
| `inventory_compliance_service.py` | **Inventory P5** — multi-tier expiry report (expired/≤7/≤30/≤90); recall quarantine + batch trace (locations + GRN provenance); cold-chain excursion auto-quarantine + release/discard; controlled-substance register (Sch. H1/X & NDPS ledger) |
| `inventory_analytics_service.py`  | **Inventory P6** — analytics roll-up (value-by-category, ABC distribution, fast/slow movers from 90-day outflow), daily at-risk digest, CSV exports (valuation, expiry) |
| `inventory_forecast_service.py`   | **Inventory P6** — statistical demand forecast from recent outflow + LLM briefing (`get_llm_client`, offline-safe); **HITL** — accept raises a draft requisition, never auto-orders |
| `feedback_admin_service.py`  | **Feedback P0/P3** — question-bank versioning, template assembly + the i18n-parity publish gate (no publish with a missing Hindi string), trigger-rule CRUD, service-relationship edges, k-anonymous pulse/scorecard department aggregates (`FEEDBACK_K_MIN` floor applied in the query layer) |
| `feedback_service.py`        | **Feedback P1–P4** — trigger engine (`handle_event`: per-rule caps + episode dedupe + patient-only global fatigue governor), journey-module assembler (emergency/ICU/OT/wait-time → frozen on the invitation), tokenised survey render/submit (scale-aware validation, DPDP consent for patients, detractor → grievance recovery in-transaction), employee cycles (scorecard edges + pulse), remind/expire lifecycle sweep, doctor ops-flags + monthly digest, clinical hooks (`fire_appointment_completed` / `fire_discharge_completed` — best-effort, never raise) |
| `feedback_360_service.py`    | **Feedback P4** — 360 slates on the appraisal machinery: nomination → approval (auto-adds cross-department raters from the service graph) → collection; subject view with per-relation anonymity floors (peer/cross-dept n≥3, upward n≥5); **HITL** AI synthesis (`get_llm_client`) — pending until a human accepts |
| `feedback_xm_service.py`     | **Feedback P5** — leadership XM reads: executive overview (patient NPS · eNPS · ops score · response rate · recovery/SLA), engagement↔experience department matrix (k-anon carried through), negative-theme ranking, closed-loop recovery queue (72 h SLA flags), idempotent implicit-signal ingestion (grievances + negative voice sentiment → `feedback_signals`) |

Service-writing conventions: [`backend/app/services/CLAUDE.md`](./app/services/CLAUDE.md).

---

## 6. Models & migrations

70+ SQLAlchemy models in `app/models/`. Migration head: **0079**.

Full field-by-field catalogue: [`docs/database_schema.md`](../docs/database_schema.md).
Model-writing conventions: [`backend/app/models/CLAUDE.md`](./app/models/CLAUDE.md).

Recent migrations:
- **0012** `slot_block_columns` — `slots.is_blocked` + `block_reason` (doctor-schedule M19.9-P1).
- **0013** `dual_mode_scheduling` — 4 tables (`doctor_availability`, `availability_override`, `opd_session`, `doctor_analytics`) + `slots.mode` + 7 `appointments` token/queue columns + `ck_appt_session_xor_slot` CHECK. See `docs/dual-mode-scheduling-design.md`.
- **0014** `appointment_checkin` — nullable `appointments.checked_in_at` (Front Desk arrival stamp, M19.10).
- **0015** `invoice_appointment` — nullable `invoices.appointment_id` FK + index (Front Desk billing idempotency + board link, M19.10).
- **0016** `money_to_paise` — **Billing E1**: invoice/line-item/payment money columns `Float`→`Integer` paise.
- **0017** `billing_tariff_master` — **Billing E2**: `rate_plans`, `tariffs`, `tariff_rates`, `payers`.
- **0018** `billing_accounts_charges` — **Billing E3**: `billing_accounts`, `charges` + nullable `account_id` on invoices/payments.
- **0019** `ipd_and_packages` — **Billing E5**: `account_type`/admit/discharge on accounts, nullable `payments.invoice_id`, `packages`, `package_items`.
- **0020** `insurance_claims` — **Billing E6**: `insurance_claims`, `claim_events`.
- **0021** `lab_orders` — **Lab L1**: lab order + order-item tables.
- **0022** `lab_report_order_item` — **Lab L1**: report ↔ order-item linkage.
- **0023** `lab_analyzer` — **Lab L2**: analyzer simulator support.
- **0024** `lab_qc` — **Lab L3-A**: QC runs + Westgard evaluation tables.
- **0025** `lab_reagent` — **Lab L3-B**: reagent lots + alerts.
- **0026** `lab_outreach` — **Lab L3-C**: home-collection / send-out outreach.
- **0027** `lab_histopath` — **Lab L3-E**: histopathology / cytology cases.
- **0028–0032** Employee/HR ERP — `employee_master`, `attendance_leave`, `payroll`, `statutory`, `tax_regime` (see `docs/employee-hr-erp-portal-design.md`).
- **0033** `ipd_wards_beds_admissions` — **Nurse/IPD P0**: `wards`, `beds`, `admissions` (the in-patient source of truth).
- **0034** `vitals_temperature_notes` — **Nurse P1**: `vitals.temperature_c` + `notes` (additive, nullable).
- **0035** `nursing_tasks_handovers` — **Nurse P2**: `nursing_tasks`, `shift_handovers`.
- **0036** `medication_administrations` — **Nurse P3**: MAR doses (unique `(medication_id, scheduled_at)`).
- **0037** `care_plans_io_escalations` — **Nurse P4**: `care_plan_items`, `intake_output_events`, `clinical_escalations`.
- **0038** `blood_bank` — **Blood Bank P0–1**: `blood_donors`, `blood_donations`, `blood_donation_screenings`, `blood_units`. New `UserRole` members `blood_bank_technician`/`blood_bank_officer` (VARCHAR, no schema change).
- **0039** `blood_bank_transfusion` — **Blood Bank P2**: `blood_requests`, `blood_crossmatches`, `blood_transfusions`, `transfusion_reactions`. New `ChargeSource.blood_bank` (VARCHAR, no schema change).
- **0040** `blood_camps` — **Blood Bank P3b**: `blood_camps` + nullable `blood_donations.camp_id`.
- **0041** `credentialing` — **HR P3.S1 (moat)**: `clinical_privileges`, `credentialing_records`, `privilege_grants`.
- **0042** `clinical_rostering` — **HR P3.S2**: `staffing_requirements` + nullable `shift_assignments.department_id`.
- **0043** `oncall_cme` — **HR P3.S3**: `on_call_assignments`, `cme_records`.
- **0044** `locum` — **HR P3.S4**: `locum_engagements`, `locum_sessions` (money in paise).
- **0045** `recruitment` — **HR Phase 2**: `job_requisitions`, `candidates` (AI résumé parsing, HITL).
- **0046** `payroll_anomaly` — **HR Phase 2**: `payroll_anomalies` (statistical + LLM, HITL).
- **0047** `performance` — **HR Phase 2 (PMS)**: `appraisal_cycles`, `appraisals`, `appraisal_goals` (AI summary HITL). Feeds NABH `HRM.APPRAISAL`.
- **0048** `training` — **HR Phase 2 (L&D)**: `training_courses`, `training_sessions`, `training_records`. Feeds NABH `HRM.TRAINING`.
- **0049** `onboarding` — **HR Phase 2**: `onboarding_cases`, `onboarding_tasks` (completion creates an Employee).
- **0050** `reimbursement` — **HR Phase 2**: `reimbursement_claims`, `reimbursement_items` (money in paise).
- **0051** `loan` — **HR Phase 2**: `employee_loans`, `loan_repayments` (flat-interest EMI schedule; paise).
- **0052** `exit` — **HR Phase 2 capstone**: `exit_cases`, `exit_clearance_items` (FnF auto-pulls loans + reimbursements; paise).
- **0053** `attrition` — **HR Phase 2**: `attrition_risks` (heuristic scan + AI retention action, HITL).
- **0054** `inventory_portal_tables` — **Inventory P1**: `inventory_items`, `inventory_stores`, `inventory_supply_batches`. New `UserRole` members `store_keeper`/`procurement_officer` (VARCHAR, no schema change).
- **0055** `inventory_vendors_grn` — **Inventory P2**: `inventory_vendors`, `inventory_goods_receipts`, `inventory_goods_receipt_lines`.
- **0056** `inventory_indents_counts` — **Inventory P3**: `inventory_indents`, `inventory_indent_lines`, `inventory_stock_counts`, `inventory_stock_count_lines`.
- **0057** `inventory_purchasing` — **Inventory P4**: `inventory_purchase_orders(_lines)`, `inventory_purchase_requisitions(_lines)`, `inventory_vendor_returns(_lines)` + `inventory_goods_receipts.po_id`.
- **0058** `inventory_compliance` — **Inventory P5**: `inventory_recall_notices`, `inventory_cold_chain_excursions`.
- **0059** `inventory_forecasts` — **Inventory P6**: `inventory_demand_forecasts` (AI suggestion, HITL).
- **0063** `voice_calls` — **Aria-Voice (Phase 1)**: `voice_calls`, `voice_call_turns`, `voice_call_analytics`, `voice_agent_health`. New `UserRole` member `command_centre` (VARCHAR, no schema change).
- HR Phase-2 models live in `models/{recruitment,payroll_anomaly,performance,training,onboarding,reimbursement,loan,exit_,attrition}.py`; routers `recruitment` / `hr_copilot` / `performance.{hr,ess}_router` / `training.{hr,ess}_router` / `onboarding` / `reimbursement.{ess,hr}_router` / `loan.{ess,hr}_router` / `exit_` / `attrition`; services `{recruitment,payroll_anomaly,performance,training,onboarding,reimbursement,loan,exit,attrition}_service`. AI summaries route through `app.ai.get_llm_client`. See `docs/features_delivered.md §1.24` + `docs/employee-hr-erp-portal-design.md §8`.
- Blood Bank models live in `models/blood_bank.py`; router `blood_bank`; services `blood_donor_service` / `blood_inventory_service` / `blood_request_service` / `blood_analytics_service` / `blood_camp_service`. See §13 + `docs/features_delivered.md`.
- Inventory portal models live in `models/inventory_portal.py` (one module, migrations `0054–0059`); router `inventory_portal`; services `inventory_portal_service` / `inventory_procurement_service` / `inventory_movement_service` / `inventory_purchasing_service` / `inventory_compliance_service` / `inventory_analytics_service` / `inventory_forecast_service`. Non-drug supply chain only — drug stock stays in Pharmacy (`models/inventory.py`). See §15 + `docs/features_delivered.md`.
- Aria-Voice models live in `models/voice_call.py` (migration `0063`); router `voice`; services `voice_service` (ingest + DPDP masking + SSE fan-out + dashboard aggregates) + `voice_analytics_service` (post-call pipeline); job `voice_analytics_drain`. The voice agent itself is a Pipecat sidecar at repo-root `voice/` (Sarvam-only). See §16 + `docs/features_delivered.md §1.26`.
- HR Phase-3 (moat) models live in `models/{credentialing,rostering,duty,locum}.py`; routers `credentialing` / `rostering` / `duty` (`oncall_router` + `cme_router`) / `locum`; services `credentialing_service` / `rostering_service` / `oncall_service` / `cme_service` / `locum_service`. See §14 + `docs/employee-hr-erp-portal-design.md` §9.
- Nurse/IPD models live in `models/ipd.py` + `models/nursing.py`; routers `ipd_admissions` + `nurse_portal`; services `ipd_service` / `nurse_*`. See `docs/features_delivered.md §1.17`.
- Billing routers: `billing_config` (catalogue, admin/finance), `billing_portal` (desk + IPD, billing-staff), `billing_claims` (TPA claims). Services under `app/services/billing/`. Money is **integer paise** everywhere — see `docs/billing-payments-portal-design.md`. Lab portal: `lab_portal` router + `lab_*` services — see `docs/lab-pathology-portal-design.md`.
- Feedback-ecosystem models live in `models/feedback.py` (12 tables — question bank/templates/trigger rules · invitations/responses/answers · derived `feedback_signals` · `service_relationships` graph · `employee_recognitions` · 360 `review_slates`/`review_slate_raters`) across migrations `0077_feedback_foundation` / `0078_feedback_phase3` / `0079_feedback_phase4`. Router `feedback`; services `feedback_{admin,360,xm}_service` + `feedback_service`; job `feedback_lifecycle`. Index: `docs/domains/feedback.md`.

### Migration discipline

- One migration per feature/fix. Sequential 4-digit prefixes.
- Always use `render_as_batch=True` (set in `alembic/env.py`) — required for `ALTER TABLE` on SQLite.
- Hand-edit autogenerate output to remove noise (whitespace-only column changes, etc.).
- Backfills go in the same migration file's `upgrade()` as raw SQL.
- **Boolean defaults**: `sa.text("true")` / `sa.text("false")` — NOT `"1"`/`"0"`. The integer form is silently accepted by SQLite but rejected by Postgres at apply time. The 0001 migration was retroactively fixed for this on May 27 2026.
- **Timestamp columns**: always `server_default=sa.func.now()` on `created_at`/`updated_at` (the `TimestampMixin` expects a DB-side default — omitting it makes ORM inserts violate NOT NULL). M19.9-P2A hit this.
- **Revision IDs ≤ 32 chars** — `alembic_version.version_num` is `VARCHAR(32)`. Pick short slugs; rename the file rather than abbreviate the date prefix.

---

## 7. AI subsystems

### 7.1 Doctor-portal AI (`app/ai/`)

```
app/ai/
├── client.py           AnthropicClient + DemoClient factory
├── anthropic_client.py Anthropic SDK wrapper with DemoClient fallback on APIError
├── demo_client.py      Deterministic canned SSE responses
├── prompts.py          System prompts for SOAP / brief / drug-interaction / discharge
├── symptom_router.py   Rule-based triage (specialty routing)
└── health_insights/    LangGraph pipeline (see 7.3)
```

Used by: `services/doctor_service` (clinical AI flows on the doctor
portal — patient brief, SOAP, drug-interaction check, discharge
summary), `services/aria_service` (legacy fallback path),
`services/health_insights_service`.

Streaming protocol: Server-Sent Events over POST. Event types:
`token`, `soap`, `discharge`, `interaction`, `done`, `error`.

### 7.2 Aria chatbot (`app/aria/`)

```
app/aria/
├── state.py        AriaState TypedDict — graph node payload
├── graph.py        build_aria_graph() — module-level cache
├── nodes.py        detect_language → classify_intent → (emergency | scope_guard | consent → retrieve → generate)
├── retriever.py    4-tier BM25 waterfall over knowledge_base/regency_knowledge.md
├── prompts.py      CONSENT_TEMPLATES, SCOPE_GUARD, EMERGENCY_RESPONSE, GREETINGS
├── tts.py          OpenAI TTS-1 nova mp3 (base64)
└── doctor_lookup.py Booking-flow doctor search
```

Knowledge source: `backend/knowledge_base/regency_knowledge.md` —
chunks delimited by `---` with `CHUNK_ID`, `INTENT`, `KEYWORDS`,
`TRIGGERS`, `LANG_ALIASES` frontmatter.

### 7.3 Patient health-insights pipeline (`app/ai/health_insights/`)

```
gather_patient_snapshot → score_node → summarise_node
```

- `data_gather.py` — pulls vitals + active meds + 90d labs + diagnoses
- `nodes.py` — `score_node` (deterministic), `summarise_node` (OpenAI)
- `state.py` — `HealthInsightsState` TypedDict
- `graph.py` — `build_insights_graph()` module-level cache

Endpoint: `POST /api/patients/me/ai-insights/regenerate`. Caregiver-aware via `get_active_patient_id`.

### 7.4 Aria-Voice post-call analytics (`app/services/voice_analytics_service.py` + `app/ai/ollama_client.py`)

Offline-first transcript intelligence — intent · sentiment · entities ·
resolution · flags · summary. A deterministic **rule-based** analyser (reuses
`app/aria/doctor_lookup.py` keyword tables + EN/HI lexicons) always produces a
result; an optional **local Ollama** model (`VOICE_ANALYTICS_MODEL`,
`OLLAMA_BASE_URL`) upgrades quality when reachable and **falls back silently**
otherwise. On-device only — caller transcripts never leave the machine (DPDP);
**OpenAI is never used here** (unlike Aria-Chat / leadership analytics).
Auto-persisted telemetry — no HITL gate, never writes a patient record. See §16.

---

## 8. Background jobs (`app/tasks/`)

| Job | Cadence | What |
|---|---|---|
| `metrics_jitter` | every 30 s | `OperationsMetric.value_current` ± 5 %, `DepartmentLoad.load_percent` ± 10 % |
| `opd_materialiser` | daily 02:00 + once at startup | M19.9-P2B/FIX2 — rolling 14-day top-up of **OPD sessions** (`opd_session_service.materialise_all`) **and Teleconsult slots** (`teleconsult_slot_service.materialise_all_teleconsult`) from doctor availability rules. `register_opd_materialiser(scheduler)`, wired in `main.py` after `start_scheduler()`. |
| `queue_keepalive` | every 5 min | M19.9-P2D — `keepalive_recompute_active`: re-anchors waiting ETAs for ACTIVE OPD sessions running late, publishes the shift over SSE. `register_queue_keepalive(scheduler)`. On-time sessions skipped. |
| `voice_analytics_drain` | every 20 s (`VOICE_ANALYTICS_INTERVAL_SECONDS`) + once at startup | **Aria-Voice Phase 3** — drains `voice_call_analytics` rows still `pending` through the offline-first post-call pipeline (the safety net behind the immediate analysis kicked off on call-end). `register_voice_analytics(scheduler)`; no-op when `VOICE_ANALYTICS_ENABLED=false`. |
| `feedback_lifecycle` | every 30 min | **Feedback ecosystem** — three idempotent passes: invitation remind/expire sweep (P0); employee cycles — due scorecard edges + pulse rules, gated by per-edge/per-rule cadence stamps (P3); implicit-signal ingestion — grievances + negative voice sentiment → `feedback_signals`, deduped by per-row refs (P5). `register_feedback_lifecycle(scheduler)`. |

Adding a job: drop a module in `app/tasks/` exposing `start(scheduler)`
and `stop(scheduler)`, register both calls inside the `lifespan`
context manager in `main.py`.

Pending jobs documented in [`docs/known_issues.md`](../docs/known_issues.md) §7.2:
- `minor_turns_18` (caregiver — flip `parent_of_minor` relationships on the 18th birthday)
- `annual_reconsent` (caregiver — annual re-consent ping for `adult_child_of_elder`)

---

## 9. Search backend (Meilisearch)

- Service: `app/services/search_service.py` (SDK: `meilisearch-python-sdk`).
- Indexes: `doctors`, `patients` — typo-tolerant via defaults.
- Indexing happens on `seed.py` run + on `scripts/import_doctors_csv.py`.
- No streaming sync — re-run seed after bulk inserts.

---

## 10. Testing

17 pytest modules in `backend/tests/`. Coverage gate: `fail_under = 70`.

| Module | Covers |
|---|---|
| `test_auth.py`         | OTP, refresh, logout, JWT 401 gate |
| `test_patients.py`     | `/me/*` shape, dashboard composition |
| `test_appointments.py` | Slots, booking, conflict 409, cancel |
| `test_doctors.py`      | List, filter, 404 |
| `test_aria.py`         | Chat streaming, emergency hard-route, Hindi parity, triage |
| `test_operations.py`   | Metrics / alerts / facilities shape + combined `/dashboard` wire-shape mapping + network band |
| `test_health.py`       | `/api/health`, `/live`, `/ready` |
| `test_billing_money.py`   | Paise arithmetic + `formatINR` (E1) |
| `test_billing_account.py` | Account + charge ledger (E3) |
| `test_billing_portal.py`  | Billing desk: collection, discount, day-close (E4) |
| `test_billing_ipd.py`     | IPD running bills + packages + discharge (E5) |
| `test_billing_claims.py`  | Insurance/TPA claim state machine (E6) |
| `test_lab_portal.py`      | Lab order lifecycle + worklist (L1) |
| `test_lab_results.py`     | Result entry + validation/sign-out (L1–L2) |
| `test_lab_analyzer.py`    | Analyzer simulator feed (L2) |
| `test_lab_westgard.py`    | QC: Westgard multi-rule evaluation (L3-A) |
| `test_lab_reference.py`   | Reference-range resolution + flagging |
| `conftest.py`          | Async client fixture, `FakeRedis`, isolated DB per test |

Coverage gaps (no pytest module yet): caregiver, health-insights,
notifications, pharmacy, frontend. See [`docs/testing_coverage.md`](../docs/testing_coverage.md).

---

## 11. Cross-cutting concerns

### Caregiver "acting-for" context

The `X-Acting-For: <patient_uuid>` header is the contract that lets a
caregiver act as their dependent across every `/me/*` endpoint without
changing URL shapes. See §3 above (authentication + `get_active_patient_id`)
and [`docs/domains/patient.md`](../docs/domains/patient.md).

### Audit + consent

Every patient-data mutation goes through `AuditMiddleware`. Every
patient-data read goes through `ConsentMiddleware`. Caregiver
mutations write a separate audit row via `caregiver_service.write_audit()`.

### DPDP policy versioning

Every consent capture pins `consent_policy_version` (currently
`"2026-05-v1"` from `app/schemas/patient.py:DPDP_POLICY_VERSION`).
Bumping the version requires shipping the new copy + retaining the old
for "what did I agree to" requests.

---

## 12. Pharmacy MVP

The largest non-doctor service surface. Replaces the legacy single-tab
refill queue with a 10-feature end-to-end pipeline. See
[`docs/features_delivered.md §1.16`](../docs/features_delivered.md)
for the feature-by-feature breakdown and
[`api_reference.md §2.7`](../docs/api_reference.md)
for the full endpoint reference.

### 12.1 Module map

```
app/models/
├── drug.py         DrugMaster, DrugInteraction
├── inventory.py    InventoryBatch (FEFO source)
└── pharmacy.py     PharmacyCounter, PharmacyToken,
                    PrescriptionSubstitution, PurchaseRequest

app/schemas/pharmacy.py    Wire-format DTOs (~30 schemas grouped by feature)
app/services/
├── pharmacy_service.py    Queue / FEFO / state-machine / invoice / token /
│                          tracking / emergency / inventory / substitution / audit
└── pharmacy_validation.py 6-check validation pipeline
app/routers/pharmacy.py    Thin transport — preserves legacy /queue + PATCH .../status
```

### 12.2 Priority scoring (F1)

Deterministic, testable, no LLM:

```
priority_score = LANE_BASE[lane]
               + (elapsed_seconds // 5)
               + sum(PATIENT_FLAG_BONUS[flag] for flag in patient.patient_flags)
```

- `LANE_BASE`: P1 = 100000 (emergency always first), P2 = 50000, P3 = 0
- `PATIENT_FLAG_BONUS`: `senior_citizen +50`, `paediatric +75`, `post_surgery +200`
- Emergency orders get an additional flat boost (`priority_score = 99999` at insertion + recomputed every poll)

### 12.3 FEFO batch picker

```python
async def _pick_fefo_batch(drug_id, hospital_id, required_qty, db) -> InventoryBatch | None:
    return (await db.execute(
        select(InventoryBatch)
        .where(
            InventoryBatch.drug_id == drug_id,
            InventoryBatch.hospital_id == hospital_id,
            InventoryBatch.status == BatchStatus.active,
            (InventoryBatch.quantity_available - InventoryBatch.quantity_reserved) >= required_qty,
        )
        .order_by(InventoryBatch.expiry_date.asc())
        .limit(1)
    )).scalars().first()
```

Always `.scalars().first()` — never `.scalar_one_or_none()`. Multiple
brands per generic name make uniqueness assumptions unsafe (this
caused the May 28 `MultipleResultsFound` regression — see
[`docs/changelog.md`](../docs/changelog.md)).

### 12.4 Validation pipeline (F2)

Six checks run in this order; each appends a `ValidationFinding` to a
list that gets persisted as JSON on `prescription_fulfillments.validation_findings`:

1. `schema` — required fields present (patient, doctor, items, qty)
2. `drug_master` — every item's `drug_code` resolves to an active drug
3. `safe_quantity` — `qty ≤ DrugMaster.max_single_dispense_qty`
4. `duplicate` — no active fulfilment for the same patient + drug in the last 24 h (unless `DrugMaster.allow_duplicate`)
5. `drug_interaction` — pairwise lookup in `drug_interactions` for every pair of items
6. `patient` — patient profile present, allergies vs prescribed drugs

Severity rules: `INFO`/`WARN` proceed (status → `validated` / `flagged_warned`); `FAIL` flags for senior review; `CRITICAL` blocks completely. Auto-runs on the first queue poll for any `pending` row.

### 12.5 Dispensing state machine (F3)

```
pending → (auto-validate) → queued | flagged   → in_preparation → quality_check → ready
                                                         ↓ (cancel)
                                                     cancelled
```

`pick` reserves FEFO batches (`quantity_reserved += qty`). `complete`
consumes them (`quantity_available -= qty; quantity_reserved -= qty`) +
generates invoice + assigns token. `cancel` rolls back reservations.

### 12.6 Auto-token allocation (F8)

```python
counter = (await db.execute(
    select(PharmacyCounter)
    .where(PharmacyCounter.hospital_id == hospital_id, PharmacyCounter.lane == lane, PharmacyCounter.is_active == True)
    .order_by(<count of tokens issued today asc>)
    .limit(1)
)).scalars().first()
```

`daily_sequence` = process-local counter (resets on backend restart;
fine for MVP demo). `token_code` format: `<LANE>-<COUNTER_LETTER>-<3-digit-seq>` e.g. `P3-A-007`.

### 12.7 Auto-invoice (F9)

Built from prescription items + drug-master prices + per-drug
`gst_rate` + senior/employee discount stub. All money in **integer
paise** until rendered. Invoice number format: `INV-YYYYMMDD-<3-digit-seq>` (process-local sequence).

### 12.8 Audit + `metadata_` gotcha

`pharmacy_service._audit()` is the only place pharmacy code writes to
`audit_logs`. **The AuditLog model's Python attribute is `metadata_`**
(trailing underscore, because `metadata` is a SQLAlchemy `Base`
attribute) — the DB column is named `metadata`. So:

```python
db.add(AuditLog(
    user_id=user_id,                # may be None when get_optional_user returned None
    action="pharmacy.complete",
    resource_type="prescription_fulfillment",
    resource_id=fulfillment.id,
    metadata_=metadata or {},       # ← trailing underscore
))
```

### 12.9 Optional-auth pattern

Pharmacy endpoints use `get_optional_user` (new in `app/dependencies.py`)
which returns `CurrentUser | None` instead of raising 401. This lets
the dispensing PWA work on shared kiosks while still attributing audit
rows whenever a token is present. Lookup endpoints, queue/lanes, and
counter-display all rely on this.

### 12.10 Polling cadences (frontend → these endpoints)

| Endpoint | Cadence | Why |
|---|---|---|
| `GET /queue/lanes` | 5 s | Pharmacist needs near-real-time view |
| `GET /orders/{id}` | on-demand | Pharmacist drives state via clicks |
| `GET /orders/{id}/tracking` | 5 s | Patient-side gentler than pharmacist-side but ≤ 5 s ETA accuracy |
| `GET /counter-display` | 3 s | TV display flash-on-change wants snappy updates |
| `GET /inventory/{summary,alerts,search}` | 60 s | Inventory churns slowly |
| `GET /audit` | 30 s | Audit grows append-only — refresh is for backfilling new rows, not animations |

No WebSocket. Polling is sufficient at MVP scale and avoids the
multi-process sticky-session pain Redis pub/sub would introduce.

---

## 13. Blood Bank (Phases 0–3b)

Greenfield, self-contained subsystem mirroring the Lab domain's conventions
(router→service→model, `get_optional_user` + frontend `<AdminGuard>`, HITL
gates, portable types, paise/audit/consent). Donors are a **separate entity**
with an optional `patient_id` link; typing + TTI screening and crossmatch run
**inside** the blood bank (not via Lab). Design: this section is the source of
record (no separate design doc yet).

### 13.1 Module map

| Layer | Files |
|---|---|
| Models    | `models/blood_bank.py` — `BloodDonor`, `BloodDonation`, `DonationScreening`, `BloodUnit`, `BloodRequest`, `BloodCrossmatch`, `BloodTransfusion`, `TransfusionReaction`, `BloodCamp` + enums |
| Migrations| `0038_blood_bank`, `0039_blood_bank_transfusion`, `0040_blood_camps` |
| Services  | `blood_donor_service` · `blood_inventory_service` · `blood_request_service` · `blood_analytics_service` · `blood_camp_service` |
| Router    | `blood_bank.py` (`/api/blood-bank/*`) |
| Roles     | `blood_bank_technician` (enters results/crossmatches) · `blood_bank_officer` (releases/discards/issues) |

### 13.2 Two HITL release gates (no auto-release)

1. **Screening** (P1): a donation's quarantined components are released to
   `available` only when an officer accepts the screening; **any reactive TTI
   marker disables Accept** (HIV / HBsAg / HCV / syphilis / malaria).
2. **Crossmatch** (P2): a reserved unit is issuable only after an officer
   accepts a **compatible** crossmatch; an incompatible crossmatch can never be
   accepted. Compatibility is enforced first at reservation
   (`is_compatible` — red-cell vs plasma vs platelet ABO/Rh matrix) and again at
   the human gate.

### 13.3 Unit state machine

`quarantine → available → reserved → crossmatched → issued → transfused`, with
`discarded` / `expired` terminal off-ramps. Expiry is component-specific
(`COMPONENT_SHELF_LIFE_DAYS`) and swept lazily on inventory reads (no job).

### 13.4 Billing + money

On issue, a per-component processing fee (`PROCESSING_FEE_PAISE`) is posted as a
`Charge` (`source = blood_bank`, `category = procedure`) to the request's
billing account when present — **integer paise** (E1 invariant).

### 13.5 Analytics, alerts, exports (P3)

Read-only roll-ups over existing tables: collection-vs-demand, wastage rate,
vein-to-issue TAT, donor retention, distributions, daily trend. Alerts (low
stock / expiring / recall) are the in-app notification surface — DLT-registered
SMS dispatch is a deliberate later integration (see `docs/compliance.md`).
CSV exports (`donors` / `stock` / `issues`) are eRaktKosh/NABH-aligned.

### 13.6 Camps + public + patient surfaces (P3b)

Donations attribute to a `BloodCamp` via `camp_id`; camp stats aggregate from
the linked rows. `GET /public/availability` is unauthenticated and PII-free.
Patient reads (`GET /me/card`, `GET /me/requests`) are caregiver-aware via
`get_active_patient_id` (`X-Acting-For`).

---

## 14. Employee/HR ERP — Phase 3 (healthcare moat)

The differentiation layer of the Employee/HR ERP programme (MVP core S0–S4.2
is the statutory-payroll + ESS base). Phase 3 chains four slices into one
integrated, HITL-gated, audited flow — **credential → privilege →
skill-mix-safe roster → on-call → CME-to-renewal → credential-gated locum** —
that no generic Indian HRMS bundles. Blueprint:
[`docs/employee-hr-erp-portal-design.md`](../docs/employee-hr-erp-portal-design.md) §9.

### 14.1 Module map

| Slice | Models (`app/models/`) | Service | Router | Migration |
|---|---|---|---|---|
| **S1 Credentialing & Privileging** | `credentialing.py` — `ClinicalPrivilege`, `CredentialingRecord`, `PrivilegeGrant` | `credentialing_service` | `credentialing` | `0041` |
| **S2 Clinical rostering** | `rostering.py` — `StaffingRequirement` (+ `ShiftAssignment.department_id`) | `rostering_service` | `rostering` | `0042` |
| **S3 On-call + CME** | `duty.py` — `OnCallAssignment`, `CmeRecord` | `oncall_service` / `cme_service` | `duty` (`oncall_router` + `cme_router`) | `0043` |
| **S4 Locum / contract** | `locum.py` — `LocumEngagement`, `LocumSession` | `locum_service` | `locum` | `0044` |

ESS reads live on `routers/employee.py`: `/me/{credentialing,privileges}` (S1),
`/me/{oncall,cme}` (S3), `/me/locum` (S4).

### 14.2 The credential gate (one rule, reused twice)

`credentialing_service.current_verified_record(employee_id)` returns the
employee's active, in-date `verified` credentialing record (or `None`). It is
the single safety predicate the moat is built on, enforced at two write points
(both raise `ValueError` → 400, never auto-proceed — root rule #2 HITL):

- **Privilege grant** (`decide_grant` action `grant`) — refuses unless a current
  verified record exists.
- **Locum activation** (`decide_engagement` action `activate`) — same gate, so
  temporary clinicians are credential-checked exactly like permanent staff.

### 14.3 Skill-mix safety (S2)

`rostering_service.evaluate_safety(department_id, date)` scores each ward-shift
against its `StaffingRequirement`: head-count floors (`min_total`/`min_nurses`/
`min_doctors`) **and** a required `ClinicalPrivilege`. Status precedence:
`unsafe` (required privilege held by nobody on duty) > `understaffed` (a floor
missed) > `safe`; shifts with no requirement are `unconfigured`. Nurse/doctor
classification is a documented heuristic (doctor = linked `doctor_id`; nurse =
designation name contains "nurse"). Privilege coverage checks granted, in-date
`PrivilegeGrant`s — wiring S2 to the S1 data.

### 14.4 Money + scope flags

Locum pay is **integer paise** (`LocumSession.amount_paise = rate × units`, flat
for a `fixed` engagement). The CME renewal credit target is an **illustrative**
default (`cme_service.DEFAULT_REQUIRED_CREDITS`) flagged for verification against
the council's CME policy — same posture as the statutory rates.

---

## 15. Inventory portal (Phases 1–6)

General (non-drug) hospital supply chain — consumables, surgical, equipment,
reagents, linen, PPE, instruments, implants, stationery. **Drug stock stays
owned by the Pharmacy portal** (`models/inventory.py` / `models/drug.py`); this
domain never touches it. One model module (`models/inventory_portal.py`), one
router (`inventory_portal`), seven services, migrations `0054–0059`.

### 15.1 Module map

| Concern | Service | Tables |
|---|---|---|
| P1 item master · stores · stock visibility | `inventory_portal_service` | `inventory_items`, `inventory_stores`, `inventory_supply_batches` |
| P2 vendors · goods receipt (GRN) · GS1 parse | `inventory_procurement_service` | `inventory_vendors`, `inventory_goods_receipts(_lines)` |
| P3 indents · FEFO transfers · cycle counts | `inventory_movement_service` | `inventory_indents(_lines)`, `inventory_stock_counts(_lines)` |
| P4 requisitions · POs · vendor returns | `inventory_purchasing_service` | `inventory_purchase_orders(_lines)`, `inventory_purchase_requisitions(_lines)`, `inventory_vendor_returns(_lines)` |
| P5 expiry tiers · recall · cold-chain · controlled | `inventory_compliance_service` | `inventory_recall_notices`, `inventory_cold_chain_excursions` |
| P6 analytics · CSV exports · AI forecast (HITL) | `inventory_analytics_service`, `inventory_forecast_service` | `inventory_demand_forecasts` |

### 15.2 Batch as the atomic unit

`SupplyBatch` (one lot of one item in one store) is the single source of truth
for stock. An item's on-hand = `SUM(quantity_available)` over its **active**
batches — there is no denormalised counter to drift. FEFO orders by
`expiry_date` (NULL/durables last). Transfers (P3) and receiving (P2) **preserve
`batch_number` across stores**, so recall tracing (P5) follows a lot wherever it
moved.

### 15.3 Separation of duties + RBAC

Reads use `get_optional_user` (open + audit-aware); mutations require
`get_current_inventory_staff` (`inventory_manager` / `store_keeper` /
`procurement_officer` / `admin`). Approvals enforce **approver ≠ raiser** →
`PermissionError` → 403 on indents (P3), POs and requisitions (P4). Every
mutation writes an append-only `audit_logs` row.

### 15.4 Compliance & safety (P5)

Tiered expiry report buckets active batches expired/≤7/≤30/≤90 days. A recall
flips matching batches to `recalled` across stores and the trace answers "where
did batch X go?" from current locations + GRN provenance. A cold-chain excursion
auto-quarantines the batch (potency loss is irreversible) until a QA
release/discard. The controlled register is a read-only Schedule H1/X & NDPS
movement ledger over `is_controlled` items.

### 15.5 AI demand forecast — HITL (P6)

Quantities are **statistical** (90-day outflow → avg daily use → cover target −
on-hand); the LLM (`app.ai.get_llm_client`, offline-safe fallback) contributes a
short procurement briefing only. Each suggestion is a `pending`
`DemandForecast` row — **never auto-ordered** (root rule #2): accept raises a
*draft* requisition for review, dismiss discards. CSV report endpoints
(`/reports/valuation.csv`, `/reports/expiry.csv`) return `text/csv`.

---

## 16. Aria-Voice telephony + Command Centre (Phases 1–3)

The standalone voice agent integrated as a **Pipecat sidecar** (repo-root
`voice/`, port 8001) that reports every call to the portal, plus the
**Command Centre** dashboard and the **post-call analytics** pipeline.
Sovereignty: the voice path is **Sarvam-only** (STT `saaras:v3`, LLM
`sarvam-30b`, TTS `bulbul:v3`) over **Exotel** — no foreign-hosted inference in
the call loop (DPDP). The portal's OpenAI Aria-Chat is never used for caller
speech; only its plain-DB `POST /api/aria/booking/search` is called for live
doctor data. Naming: **Aria-Voice** (phone) vs **Aria-Chat** (web).

### 16.1 Module map

```
voice/ (sidecar)            server.py (Exotel WS /ws/exotel) · bot.py (Pipecat pipeline +
                            transcript reporting) · knowledge.py (KB + doctor-search grounding;
                            reads backend/knowledge_base/regency_knowledge.md) · portal_client.py
app/models/voice_call.py    voice_calls · voice_call_turns · voice_call_analytics · voice_agent_health
app/routers/voice.py        /api/voice — internal ingest (shared-secret) + role-gated reads + SSE
app/services/voice_service.py            ingest · DPDP masking · SSE fan-out · dashboard aggregates
app/services/voice_analytics_service.py  post-call pipeline (rules + optional Ollama)
app/ai/ollama_client.py     on-device JSON LLM client (fails to None)
app/tasks/voice_analytics_drain.py       periodic pending-row sweeper
```

### 16.2 Integration shape

Sidecar → portal over HTTP (shared secret `VOICE_INGEST_SECRET`, header
`X-Voice-Ingest-Secret`, `hmac.compare_digest`, **fails closed**). Ingest
endpoints are **idempotent on `call_sid`**. Live updates reuse the in-process
`queue_events` broker on a single `voice:live` channel; the dashboard SSE
(`GET /live/stream`) is JWT-gated via `?token=` because it carries transcript
text (unlike the no-auth OPD queue stream). New role **`command_centre`**
(VARCHAR, no migration) + `get_current_command_centre` gate.

### 16.3 DPDP

No raw caller MSISDN is stored — only a masked display form + a salted SHA-256
(`VOICE_CALLER_HASH_SALT`) for repeat-caller detection. Consent is captured
with timestamp + `VOICE_CONSENT_POLICY_VERSION`.

### 16.4 Post-call analytics

See §7.4. Triggered immediately on call-end (fire-and-forget, own session) +
the `voice_analytics_drain` sweeper (§8). `analyze_call` is idempotent
(`pending → processing → done`) and reconciles `call.outcome`/`escalated` with
the analysed resolution so dashboard KPIs reflect post-call truth.

### 16.5 Known constraints

Sarvam LLM time-to-first-token ~3.9 s dominates per-turn latency (target
<1.2 s); per-turn Sarvam latency capture into `voice_call_turns` / health is a
tracked follow-up (those fields are null until then). Human-transfer is out of
scope (escalation = flag + callback). Local tunnel only (free Cloudflare/ngrok).
Tests: `backend/tests/test_voice.py` + `test_voice_analytics.py`.

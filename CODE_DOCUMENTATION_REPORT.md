# Code Documentation Report — Regency Healthcare

**Last refreshed:** 2026-05-29
**Companion:** [`Architecture.md`](./Architecture.md) — system design.
This file = features delivered, API reference, data models, config,
scripts, tests, known gaps, and a delivery changelog.

---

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
- **Status** — Complete; covered in Architecture §18.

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
- **Status** — Complete; covered in Architecture §14.2.

### 1.8 Prescriptions + refills + pharmacy fulfilment
- **What** — Patient list/detail, refill request, refill history. Pharmacy queue with fulfilment state machine.
- **Lifecycle** — Prescription: `draft → active → expired | cancelled`. Fulfilment: `pending → dispensing → ready → collected`. Refill: `pending → approved | rejected`.
- **Files** — `backend/app/routers/prescriptions.py`, `routers/pharmacy.py`, `services/prescription_service.py`, `frontend/app/(portal)/portal/prescriptions/page.tsx`, `frontend/app/(admin)/pharmacy/page.tsx`.
- **Status** — Complete; covered in Architecture §14.3.

### 1.9 Billing & Payments
- **What** — Per-patient invoice list, invoice detail with line items + payment history, summary (total billed/paid/outstanding). Print-friendly invoice view.
- **Lifecycle** — `unpaid → partial → paid`.
- **Files** — `backend/app/routers/billing.py`, `services/billing_service.py`, `frontend/app/(portal)/portal/billing/page.tsx`.
- **Status** — Complete; covered in Architecture §14.4.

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
- **Status** — Core flows complete; Aadhaar OTP, ABDM linking, document upload, DLT SMS, admin review panel are stubbed with `TODO` markers (Architecture §19.9).

### 1.13 Aria AI chatbot
- **What** — LangGraph + OpenAI GPT-4o-mini chatbot with vectorless BM25 RAG, voice (Whisper STT + TTS), DPDP consent gating, in-chat 3-step appointment booking. 8 endpoints.
- **Files** — `backend/app/aria/*`, `routers/aria.py`, `services/aria_service.py`, `frontend/components/aria/*`.
- **Status** — Complete; covered in Architecture §17.

### 1.14 Doctor's portal
- **What** — OPD queue (status machine), clinical canvas (vitals / meds / history tabs), SOAP authoring (manual / voice / AI-streaming HITL), e-prescriptions with AI drug-interaction checks, IPD admissions with AI discharge summaries, weekly schedule + block-time, notifications, 29 clinical templates across 17 specialties.
- **Files** — `backend/app/routers/doctor_portal.py` (60+ endpoints), `services/doctor_service.py`, `frontend/app/(doctor)/doctor/*`, `frontend/components/doctor/*`.
- **Status** — Complete; covered in Architecture §10-§13.

### 1.15 Hospital operations dashboard
- **What** — Live-looking KPI tiles, alerts list, department-load bars, facility selector, platform stats.
- **Files** — `backend/app/routers/operations.py`, `services/operations_service.py`, `models/operations_metric.py`, `frontend/app/(admin)/operations/page.tsx`.
- **Background** — `metrics_jitter` APScheduler job mutates baselines every 30 s for the demo (see Architecture §26).
- **Status** — Complete.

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

### 1.17 Nurse portal
- **What** — Ward-centric dashboard with three tabs (Ward Overview / My Tasks / Vitals Log), four-metric header.
- **Files** — `frontend/app/(admin)/nurse/page.tsx`, MSW handlers only.
- **Status** — Frontend complete (MSW-mocked); **backend router not yet implemented** (Architecture §15.3).

### 1.18 Grievance system
- **What** — Public submission form + admin queue + status workflow.
- **Files** — `backend/app/routers/grievance.py`, `models/grievance_ticket.py`, `frontend/app/(public)/grievance/page.tsx`, `frontend/app/(admin)/admin/grievances/page.tsx`.
- **Status** — Complete; covered in Architecture §23.

### 1.19 Staff hub (`/staff-portal`)
- **What** — Card grid linking each staff role to its portal (doctor / pharmacist / nurse / admin).
- **Files** — `frontend/app/(admin)/staff-portal/page.tsx`.
- **Status** — Complete.

### 1.20 Doctor CSV import script
- **What** — One-shot CLI to bulk-load doctors from a CSV (real Regency dataset). Pushes to Postgres + Meili.
- **Files** — `backend/scripts/import_doctors_csv.py`.
- **Status** — Complete; idempotent on `registration_number`.

---

## 2. API Reference

All routes are mounted under `/api`. Auth column: `Public` = no token,
`Patient` = patient JWT, `Doctor` / `Admin` / `Nurse` / `Pharmacist`
= staff JWT with that role, `Any` = any authenticated user.

### 2.1 Auth (`routers/auth.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `POST` | `/api/auth/patient/register` | Public | Self-service patient sign-up (address + 3 consents) |
| `POST` | `/api/auth/patient/login`    | Public | Mobile + password → dispatches OTP |
| `POST` | `/api/auth/patient/change-password` | Patient | Change password |
| `POST` | `/api/auth/staff/login`      | Public | Username + password → staff JWT |
| `POST` | `/api/auth/staff/change-password`   | Staff   | Rotate own password from `/staff/profile` (role-agnostic — same service as patient flow, split URL for audit) |
| `POST` | `/api/auth/otp/send`         | Public | (Re)send OTP for a mobile |
| `POST` | `/api/auth/otp/verify`       | Public | OTP → access + refresh tokens |
| `POST` | `/api/auth/refresh`          | Public | Refresh-token → new access token |
| `POST` | `/api/auth/logout`           | Any    | Blacklist refresh token; 204 |

### 2.2 Patient portal (`routers/patients.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`   | `/api/patients/me`                          | Patient | Active-patient profile |
| `GET`   | `/api/patients/me/dashboard`                | Patient | Composite dashboard payload |
| `GET`   | `/api/patients/me/vitals`                   | Patient | Vitals history (last 30) |
| `GET`   | `/api/patients/me/medications?status=`      | Patient | Medication list (optional filter) |
| `GET`   | `/api/patients/me/records`                  | Patient | Health records |
| `GET`   | `/api/patients/me/appointments?status=&page=&size=` | Patient | Paginated appointments |
| `PATCH` | `/api/patients/me/profile`                  | Patient | Partial update (caregiver perm-gated) |
| `POST`  | `/api/patients/me/ai-insights/regenerate?language=en\|hi` | Patient | Regenerate health score + summary |
| `GET`   | `/api/patients/{patient_id}/dashboard`      | Patient | Legacy id-in-URL dashboard |
| `GET`   | `/api/patients/{patient_id}/vitals`         | Patient | Legacy vitals |
| `GET`   | `/api/patients/{patient_id}/appointments?status=&page=&size=` | Patient | Legacy appointments |
| `GET`   | `/api/patients/{patient_id}/medications?status=` | Patient | Legacy medications |
| `GET`   | `/api/patients/{patient_id}/records`        | Patient | Legacy records |
| `GET`   | `/api/patients/{patient_id}/reports`        | Patient | Legacy lab reports |
| `GET`   | `/api/patients/{patient_id}/ai-summary?language=` | Patient | **Legacy** SSE text-stream summary |
| `PATCH` | `/api/patients/{patient_id}/profile`        | Patient | Legacy profile update |

Every `/me/*` endpoint resolves the target via `get_active_patient_id`
so the same URL serves both the signed-in user and any dependent the
caregiver is currently "acting for". See Architecture §3 and §19.11.

### 2.3 Appointments (`routers/appointments.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`   | `/api/appointments/mine`                | Patient | Active patient's appointments (caregiver-aware) |
| `GET`   | `/api/appointments/slots?doctor_id=&date=` | Public | Available slots |
| `POST`  | `/api/appointments`                     | Patient | Book a slot (caregiver-aware) |
| `GET`   | `/api/appointments/{id}`                | Any     | Appointment detail |
| `PATCH` | `/api/appointments/{id}/cancel`         | Patient | Cancel with optional reason (204) |

### 2.4 Public doctor / specialty / hospital (`routers/doctors.py`, `specialties.py`, `hospitals.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/api/doctors`                          | Public | List (filter `?specialty=`, `?city=`, `?sort=name\|rating\|experience`) |
| `GET` | `/api/doctors/search?q=`                | Public | Meilisearch-backed typo-tolerant search |
| `GET` | `/api/doctors/me/queue`                 | Doctor | Doctor's own appointment queue |
| `GET` | `/api/doctors/{id}`                     | Public | Full profile |
| `GET` | `/api/doctors/{id}/availability?date=`  | Public | Free slots on a date |
| `GET` | `/api/doctors/{id}/slots?date=`         | Public | Alias of `/availability` (legacy) |
| `GET` | `/api/specialties`                      | Public | All specialties + doctor count |
| `GET` | `/api/specialties/{slug}`               | Public | Specialty detail |
| `GET` | `/api/hospitals`                        | Public | All hospitals (now includes `address_en` on the list response) |
| `GET` | `/api/hospitals/{slug}`                 | Public | Hospital detail |

### 2.5 Lab Reports (`routers/lab_reports.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`  | `/api/lab-reports/patient/{patient_id}?status=` | Patient | List for patient |
| `GET`  | `/api/lab-reports/{report_id}`          | Patient | Detail with result items + AI summary |
| `POST` | `/api/lab-reports/{report_id}/viewed`   | Patient | Mark released → viewed (204) |
| `GET`  | `/api/lab-reports/patient/{patient_id}/trending?loinc_code=` | Patient | Time-series for a LOINC code |

### 2.6 Prescriptions (`routers/prescriptions.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`  | `/api/prescriptions/patient/{patient_id}?status=&page=&size=` | Patient | Prescription list |
| `GET`  | `/api/prescriptions/{prescription_id}`  | Patient | Detail (items + fulfilments + refill history) |
| `POST` | `/api/prescriptions/{prescription_id}/refill-request?patient_id=` | Patient | Submit refill request (201) |

### 2.7 Pharmacy (`routers/pharmacy.py`)

Most B2+ endpoints use `get_optional_user` so they work with or
without a token (audit attribution is best-effort). Legacy routes
preserved for backward compat.

**Legacy**

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`   | `/api/pharmacy/summary?hospital_id=`               | Optional   | Top-strip KPIs: `{sku_count, pending_refills, dispensed_today, low_stock, expiring_30d, inventory[], refill_queue[]}` — drives the cards above every tab on `/pharmacy` |
| `GET`   | `/api/pharmacy/queue?status=&limit=`               | Pharmacist | Flat fulfilment queue (kept for the old refill UI) |
| `PATCH` | `/api/pharmacy/fulfillments/{fulfillment_id}/status` | Pharmacist | Advance legacy state machine (204) |

**B2 — Queue + dispensing state machine**

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`  | `/api/pharmacy/queue/lanes?hospital_id=`            | Optional | 3-lane grouped queue with priority scoring + emergency flag |
| `GET`  | `/api/pharmacy/orders/{fulfillment_id}`             | Optional | Full order detail (header + items + batches + validation findings) |
| `POST` | `/api/pharmacy/orders/{fulfillment_id}/pick`        | Optional | Reserve FEFO batches → status `in_preparation` |
| `POST` | `/api/pharmacy/orders/{fulfillment_id}/verify-item` | Optional | Match a scanned barcode / drug code against a pending item |
| `POST` | `/api/pharmacy/orders/{fulfillment_id}/complete`    | Optional | Consume reservations + auto-invoice + auto-token → status `ready` |
| `POST` | `/api/pharmacy/orders/{fulfillment_id}/cancel`      | Optional | Roll back reservations + status `cancelled` (reason ≥ 3 chars) |
| `GET`  | `/api/pharmacy/orders/{fulfillment_id}/tracking`    | Optional | 5-step timeline + ETA + token + invoice for the patient-facing screen |
| `GET`  | `/api/pharmacy/counters?hospital_id=`               | Optional | Counter list for assignment debugging |

**B3 — Validation + emergency**

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `POST` | `/api/pharmacy/orders/{fulfillment_id}/validate` | Optional | Re-run the 6-check validation pipeline; persists findings |
| `POST` | `/api/pharmacy/orders/emergency`                 | Optional | Create a P1 fulfilment with priority_score=99999, 5-min SLA |

**B4 — Inventory + substitution + display + audit**

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`  | `/api/pharmacy/inventory/summary?hospital_id=`                          | Optional | 5 KPIs: sku_count, low_stock, near_expiry, out_of_stock, pending_purchase_requests |
| `GET`  | `/api/pharmacy/inventory/alerts?hospital_id=&limit=`                    | Optional | Mixed alert feed: out-of-stock + near-expiry + low-stock with suggested actions |
| `GET`  | `/api/pharmacy/inventory/search?q=&hospital_id=&limit=`                 | Optional | Stock-search table rows |
| `POST` | `/api/pharmacy/purchase-requests`                                       | Optional | Create a PR row; audits `pharmacy.pr_raise` |
| `GET`  | `/api/pharmacy/purchase-requests?hospital_id=&status=`                  | Optional | PR list |
| `GET`  | `/api/pharmacy/orders/{fulfillment_id}/substitutions/suggest?drug_id=&required_qty=` | Optional | Ranked substitutes (generic / therapeutic / brand) with stock + price delta + bioequivalence |
| `POST` | `/api/pharmacy/orders/{fulfillment_id}/substitutions`                   | Optional | Propose a substitute for a prescription item |
| `POST` | `/api/pharmacy/substitutions/{substitution_id}/approve`                 | Optional | Pharmacist or doctor approval (depending on `doctor_review_required`) |
| `POST` | `/api/pharmacy/substitutions/{substitution_id}/reject`                  | Optional | Reject substitution proposal |
| `GET`  | `/api/pharmacy/counter-display?hospital_id=`                            | **Public** | Counter board for the waiting-area TV (no auth, polled every 3 s) |
| `GET`  | `/api/pharmacy/audit?user_id=&entity_id=&action_prefix=&page=&size=`    | Admin/Pharmacist | Paginated audit-log search |

**Lookup helpers**

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`  | `/api/pharmacy/lookup/patients?q=`              | Optional | Type-ahead for the emergency-order modal |
| `GET`  | `/api/pharmacy/lookup/drugs?q=&hospital_id=`    | Optional | Drug picker for emergency-order line items |

### 2.8 Billing (`routers/billing.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/api/billing/patient/{patient_id}?status=`         | Patient | Invoice list |
| `GET` | `/api/billing/patient/{patient_id}/summary`         | Patient | Total billed / paid / outstanding |
| `GET` | `/api/billing/{invoice_id}`                         | Patient | Invoice detail + line items + payments |

### 2.9 Notifications (`routers/notifications.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`  | `/api/notifications/{user_id}`               | Any | Notification list |
| `GET`  | `/api/notifications/{user_id}/unread-count`  | Any | Unread badge value |
| `POST` | `/api/notifications/{notification_id}/read`  | Any | Mark single read (204) |
| `POST` | `/api/notifications/{user_id}/read-all`      | Any | Mark all read (204) |

### 2.10 Caregiver (`routers/caregivers.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET`    | `/api/caregiver/profile`                   | Patient | Idempotent get-or-create caregiver profile |
| `GET`    | `/api/caregiver/dependents`                | Patient | List managed dependents |
| `GET`    | `/api/caregiver/dependents/{patient_id}`   | Patient | Full dependent profile |
| `PATCH`  | `/api/caregiver/dependents/{patient_id}`   | Patient | Update (gated on `can_update_profile`) |
| `POST`   | `/api/caregiver/relationships`             | Patient | Add dependent (201) |
| `DELETE` | `/api/caregiver/relationships/{id}`        | Patient | Revoke a relationship |
| `POST`   | `/api/caregiver/consent/request-otp`       | Patient | Generate + cache OTP |
| `POST`   | `/api/caregiver/consent/verify-otp`        | Patient | Verify → relationship active |
| `POST`   | `/api/caregiver/session/switch-context`    | Patient | Validate a tab's active context |

### 2.11 Aria (`routers/aria.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `POST` | `/api/aria/chat`             | Public | One LangGraph turn (+ optional TTS audio_base64) |
| `POST` | `/api/aria/transcribe`       | Public | Whisper STT for an audio blob |
| `GET`  | `/api/aria/health`           | Public | Readiness — `{chunks_loaded, model}` |
| `POST` | `/api/aria/booking/search`   | Public | Doctor search for in-chat picker |
| `GET`  | `/api/aria/booking/slots`    | Public | Slot list for doctor + date |
| `POST` | `/api/aria/booking/confirm`  | Public | Create guest Patient + book |
| `POST` | `/api/aria/chat-stream`      | Public | **Deprecated** — legacy SSE chat |
| `POST` | `/api/aria/triage`           | Public | Rule-based triage (doctor portal) |

### 2.12 Doctor portal (`routers/doctor_portal.py`)

60+ endpoints under `/api/doctor/*` covering queue, patient canvas
(vitals / meds / history), clinical notes (CRUD + amend + countersign),
prescriptions (incl. sign), IPD (list / detail / discharge), schedule
(grid + block-time), notifications, templates, and AI streaming (patient
brief, SOAP, drug-interaction, discharge-summary). Architecture §10-§12
covers the workflow shapes; the actual function definitions are
the authoritative contract — read `routers/doctor_portal.py`.

### 2.13 Operations / Grievance / Records / Health

See §21, §23, and §27 in `Architecture.md` for endpoint tables.

### 2.14 Auto-attached request headers (frontend → backend)

| Header | Source | Sent when |
|---|---|---|
| `Authorization: Bearer <jwt>` | Zustand `token` | Always when present |
| `X-Acting-For: <patient_uuid>`| Zustand `activeDependentId` | Set + path does NOT start with `/caregiver/` |
| `Content-Type: application/json` | Hard-coded | All requests |
| `X-Request-ID` (response only) | `RequestIDMiddleware` | Every response — quote in bug reports |

### 2.15 Example: book an appointment as a caregiver

Request:
```http
POST /api/appointments
Authorization: Bearer eyJ…
X-Acting-For: 6984cd63-ad36-4dc0-a90f-0e8b7118fe78    # Vihan's patient_id
Content-Type: application/json

{
  "slot_id": "f1c0a8e6-…",
  "type": "opd",
  "chief_complaint": "Persistent cough since 3 days"
}
```

Response (`201 Created`):
```jsonc
{
  "id": "8e2b…",
  "patient_id": "6984cd63-ad36-4dc0-a90f-0e8b7118fe78",
  "doctor_id":  "c40a…",
  "doctor_name":"Dr. Arvind Patel",
  "specialty_name_en": "Pulmonology",
  "hospital_name_en":  "Regency Hospital, Kanpur",
  "type":   "opd",
  "status": "confirmed",
  "appointment_date": "2026-06-03",
  "appointment_time": "10:30:00",
  "chief_complaint":  "Persistent cough since 3 days",
  "slot": { "id": "f1c0a8e6-…", "start_time": "10:30:00", "end_time": "10:45:00", "is_booked": true }
}
```

---

## 3. Data Models & Database Schema

All models use portable SQLAlchemy types (`sa.Uuid`, `sa.JSON`,
`sa.String`, `sa.Float`) so they run on both Postgres and SQLite.
Definitions in `backend/app/models/`.

### 3.1 Identity & access

| Table | Key columns | Purpose |
|---|---|---|
| `users` | `id`, `mobile UNIQUE`, `email`, `role`, `is_active`, `password_hash`, `last_login_at` | One row per auth principal |
| `patients` | `id`, `user_id NULL FK→users`, `full_name`, `date_of_birth`, `gender`, `blood_group`, `abha_id`, `conditions JSON`, `allergies JSON`, `emergency_contact JSON`, `ai_health_score`, `ai_score_delta`, `ai_score_updated_at`, `ai_summary`, address fields (`address_line1/2`, `landmark`, `city`, `district`, `state`, `country`, `pincode`), consent fields (`consent_data_processing`, `consent_marketing`, `consent_abdm_sharing` + each `_at`, `consent_policy_version`, `abdm_sharing_at`) | Clinical profile; `user_id` nullable since migration 0010 |
| `consents` | `id`, `patient_id FK`, `purpose`, `version`, `granted_at`, `expires_at`, `withdrawn_at`, `ip_address` | HIPAA-style purpose-scoped consent |
| `audit_logs` | `id`, `user_id`, `action`, `resource_type`, `resource_id`, `ip_address`, `user_agent`, `request_id`, `timestamp`, `metadata_ JSON` | Append-only audit trail |

### 3.2 Caregiver subsystem (migration 0009 + 0010)

| Table | Purpose |
|---|---|
| `caregiver_profiles` | 1:1 with `users`; flags + `max_dependents_allowed` |
| `caregiver_relationships` | (caregiver, dependent_patient) link + 9 permission flags + DPDP consent stamp + status + expiry |
| `caregiver_audit_log` | Append-only mutation log |
| `dependent_linked_devices` | Per-dependent phones for OTP routing |

### 3.3 Clinical & catalogue

| Table | Purpose |
|---|---|
| `doctors` | Profile, specialty / hospital FK, fee, rating, languages JSON, available_days JSON, `registration_number` (since 0005) |
| `specialties` | `name_en`, `name_hi`, `slug`, `icon_name` (Lucide), `description_en/hi`, `sort_order`, `doctor_count` |
| `hospitals` | `name_en/hi`, `slug`, `city`, `address_en/hi`, `phone`, `emergency_phone`, `total_beds`, `icu_beds`, `nabh_accredited`, `established_year` |
| `slots` | `doctor_id`, `date`, `start_time`, `end_time`, `is_booked` |
| `appointments` | `patient_id`, `doctor_id`, `hospital_id`, `slot_id`, `appointment_date`, `appointment_time`, `type` enum, `status` enum, `chief_complaint`, `notes` |
| `vitals` | `patient_id`, `recorded_at`, `bp_systolic/diastolic`, `blood_sugar`, `heart_rate`, `spo2`, `weight_kg`, `recorded_by` enum |
| `medications` | `patient_id`, `name`, `generic_name`, `dose`, `frequency`, `with_food`, `status`, `refill_due bool`, `prescribed_at`, `valid_until`, `prescribed_by FK→doctors` |
| `health_records` | `patient_id`, `record_type`, `title`, `file_url`, `recorded_date` |

### 3.4 Patient lifecycle (migration 0002)

| Table | Purpose |
|---|---|
| `encounters` | One row per visit — patient × doctor × hospital × date |
| `consultation_notes` | SOAP notes (patient-visible summary) |
| `diagnoses` | ICD-10 coded diagnoses per encounter |
| `lab_reports` / `lab_result_items` / `lab_report_summaries` | Lab panels with per-test results + AI summary |
| `prescriptions` / `prescription_items` / `prescription_fulfillments` / `refill_requests` | Digital Rx + pharmacy fulfilment pipeline |
| `invoices` / `invoice_line_items` / `payments` | Billing |
| `notifications` | Multi-channel notification log |

### 3.5 Doctor portal / IPD / Operations

| Table | Purpose |
|---|---|
| `soap_notes` | Doctor-portal SOAP notes (separate from `consultation_notes` for the AI-streaming HITL pipeline) |
| `operations_metric` | Dashboard KPI baselines (jittered every 30 s) |
| `grievance_tickets` | Public-grievance workflow |
| `reports` | Generic structured reports table |

### 3.6 Pharmacy MVP (migration 0011)

| Table | Key columns | Purpose |
|---|---|---|
| `drug_master` | `drug_code UNIQUE`, `barcode`, `name_en/hi`, `generic_name`, `brand_name`, `strength`, `form` (DrugForm enum), `therapeutic_class`, `mrp_paise INT`, `gst_rate FLOAT`, `max_single_dispense_qty`, `reorder_point`, `controlled_schedule` (ControlledSchedule enum), `requires_prescription BOOL`, `allow_duplicate BOOL`, `is_active BOOL` | Catalogue of every dispensable drug. `mrp_paise` stored as Integer paise (never Float rupees). |
| `drug_interactions` | `drug_a_id`, `drug_b_id` (stored undirected — smaller UUID always first), `severity` (InteractionSeverity), `message_en/hi`, `recommendation_en` | Drug-drug interaction lookup powering F2 check #5. |
| `inventory_batches` | `drug_id`, `hospital_id`, `batch_number`, `mfg_date`, `expiry_date`, `quantity_available INT`, `quantity_reserved INT`, `cost_price_paise INT`, `mrp_paise INT`, `status` (BatchStatus), `vendor_name`, `received_at` | FEFO source. Pick reserves; complete consumes; cancel rolls back. `quantity_available - quantity_reserved` = free stock. |
| `pharmacy_counters` | `hospital_id`, `lane` (PharmacyLane: p1/p2/p3), `counter_number`, `label_en/hi`, `is_active` | Physical pickup counters; load-balancer picks the one with fewest tokens issued today. |
| `pharmacy_tokens` | `fulfillment_id`, `counter_id`, `token_code` (e.g. `P3-A-007`), `daily_sequence`, `status` (TokenStatus: waiting/called/collected/expired), `assigned_at`, `called_at`, `collected_at`, `expired_at` | One per completed dispensing. Token code shown to patient + on TV. |
| `prescription_substitutions` | `fulfillment_id`, `prescription_item_id`, `original_drug_id`, `substitute_drug_id`, `sub_type`, `status`, `reason`, `doctor_review_required BOOL`, `proposed_by`, `approved_by`, `approved_at`, `patient_notified_at` | F7 substitution proposals + approval trail. |
| `purchase_requests` | `drug_id`, `hospital_id`, `quantity_requested`, `trigger` (low_stock / out_of_stock / manual), `status`, `reason`, `notes`, `raised_by`, `raised_at`, `approved_by`, `approved_at` | Raised by inventory dashboard alerts. Approval workflow stubbed (always-pending in MVP). |

**Extended PrescriptionFulfillment columns** (added to existing table):
`lane`, `priority_score`, `is_emergency BOOL`, `sla_target_seconds INT`,
`queued_at`, `validated_at`, `picked_at`, `quality_check_at`,
`ready_at`, `cancelled_at`, `validation_status` (ValidationStatus
enum: pending/passed/warned/flagged/invalid), `validation_findings JSON`,
`flagged_reason`, `senior_review_required BOOL`, `cancellation_reason`.

**Extended Patient column** (added to existing table):
`patient_flags JSON` — list of `senior_citizen | paediatric | post_surgery | …`
used by the priority-score formula.

**FulfillmentStatus enum** — extended with: `queued`, `validated`,
`flagged`, `in_preparation`, `quality_check`, `cancelled`. Legacy
values (`pending`, `dispensing`, `ready`, `collected`) preserved.

### 3.7 Migration approach

- Tool: Alembic; `alembic/env.py` sets `render_as_batch=True` so
  `ALTER TABLE` works on SQLite.
- One migration per feature/fix. Current head: **`0011_pharmacy_mvp_tables`**.
- Apply: `make migrate` (Docker) or `alembic upgrade head` (local).
- **Portable Boolean defaults** — always `sa.text("true")` / `sa.text("false")`, never `sa.text("1")` / `sa.text("0")` (Postgres rejects the integer form; SQLite tolerates both). The 0001 migration was retroactively fixed for this in the May 2026 infra pass.
- **Alembic revision IDs are capped at 32 chars** (`version_num VARCHAR(32)`). Keep names short: `0007_patient_address_consents` ✅, `0007_patient_address_and_consents` ❌ (renamed in-place).
- Migration list:

  | # | Name | Purpose |
  |---|---|---|
  | 0001 | `initial_schema` | Core tables (users, patients, doctors, specialties, hospitals, slots, appointments, vitals, medications, health_records, consents, audit_logs) |
  | 0002 | `patient_lifecycle_tables` | Encounters, lab reports, prescriptions, fulfilment, invoices, payments, notifications |
  | 0003 | `user_password_hash` | Password hash column on users |
  | 0004 | `staff_login_columns` | Email + display_name for staff JWTs |
  | 0005 | `doctor_registration_number` | NMC reg-number column on doctors |
  | 0006 | `patient_ai_summary` | Persisted AI summary + score delta |
  | 0007 | `patient_address_consents` | Address columns + 3 DPDP consent flags |
  | 0008 | `patient_district` | District column for facility routing |
  | 0009 | `caregiver_tables` | 4 caregiver tables + partial unique index |
  | 0010 | `patient_user_id_nullable` | Relax `patients.user_id` to NULL-able + backfill dependents |
  | 0011 | `pharmacy_mvp_tables` | 7 new pharmacy tables + 15 columns on fulfilment + `patient_flags` JSON |

---

## 4. Configuration & Environment Variables

Loaded by `pydantic-settings` from `.env` (project root) or process
env. Source of truth: `backend/app/config.py`. Frontend reads
`NEXT_PUBLIC_*` at build time.

> **`.env` path resolution** — `pydantic-settings`' `env_file=".env"`
> resolves relative to CWD, which inside the backend container is
> `/app` (i.e. `backend/`). The real `.env` lives at the project
> root. Fixed by computing the path explicitly:
> ```python
> _PROJECT_ROOT_ENV = Path(__file__).resolve().parent.parent.parent / ".env"
> model_config = SettingsConfigDict(env_file=(str(_PROJECT_ROOT_ENV), ".env"), …)
> ```
> Symptom before the fix: `OPENAI_API_KEY` looked empty, Aria fell back
> to offline-stub mode, and `EMERGENCY_PHONE` defaulted to the wrong number.

### 4.1 Backend

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DATABASE_URL`               | No  | `sqlite+aiosqlite:///./regency.db` | SQLAlchemy async URL. Set to `postgresql+asyncpg://…` in prod. |
| `REDIS_URL`                  | No  | `` (empty)                         | Empty → in-memory `_MemoryRedis` fallback. Single-worker dev only. |
| `MEILISEARCH_URL`            | No  | `http://localhost:7700`            | Meilisearch base URL |
| `MEILISEARCH_KEY`            | No  | `regency_meili_dev`                | Master key |
| `JWT_SECRET`                 | **Yes** in prod | `dev_secret_change_this_in_production_abcdef1234567890` | ≥ 32 chars; startup validator rejects shorter values |
| `JWT_ALGORITHM`              | No  | `HS256` | |
| `ACCESS_TOKEN_EXPIRE_MINUTES`| No  | `1440` (24 h) | Access JWT lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS`  | No  | `30` | Refresh JWT lifetime |
| `ANTHROPIC_API_KEY`          | No  | `` | Empty → `DemoClient` for doctor-portal AI flows |
| `OPENAI_API_KEY`             | No  | `` | Empty → Aria + health-insights fall back to deterministic stubs |
| `OPENAI_MODEL`               | No  | `gpt-4o-mini` | Aria + health-insights model |
| `ARIA_MAX_TOKENS`            | No  | `200` | Per-turn cap |
| `ARIA_TEMPERATURE`           | No  | `0.3` | Low for factual replies |
| `ARIA_KNOWLEDGE_PATH`        | No  | `knowledge_base/regency_knowledge.md` | BM25 RAG source |
| `APP_ENV`                    | No  | `development` | Controls log format + dev OTP visibility + CORS |
| `LOG_LEVEL`                  | No  | `INFO` | `DEBUG` / `INFO` / `WARNING` … |
| `CORS_ORIGINS`               | No  | `http://localhost:3000` | Comma-separated |
| `EMERGENCY_PHONE`            | No  | `9228052805` (per `.env.example`); code default `0512-308111` | Surfaced to Aria + emergency banners |

### 4.2 Frontend (build-time)

| Variable | Default | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_URL`         | `http://localhost:8000` | Used by docker-compose only; local dev uses Next.js rewrites |
| `API_URL`                     | (none — set in `frontend/.env.local` for local dev) | Backend target for `/api/*` rewrites |
| `NEXT_PUBLIC_EMERGENCY_PHONE` | `9228052805` | Shown on emergency banners |
| `NEXT_PUBLIC_APP_ENV`         | `development` | Toggles dev affordances |
| `NEXT_PUBLIC_USE_MSW`         | `false` | `true` → frontend hits MSW mocks instead of the real backend |

---

## 5. Scripts & Commands

### 5.1 Root Makefile

| Command | What it does |
|---|---|
| `make dev`     | Copy `.env.example → .env` if missing, then `docker compose up --build` |
| `make seed`    | `docker compose exec backend python seed.py` (idempotent) |
| `make migrate` | `docker compose exec backend alembic upgrade head` |
| `make test`    | `docker compose exec backend pytest -v --tb=short --cov=app --cov-report=term-missing` |
| `make lint`    | Backend (`ruff check . && mypy .`) + frontend (`npm run lint && npm run typecheck`) |
| `make logs`    | `docker compose logs -f backend frontend` |
| `make shell`   | `docker compose exec backend bash` |
| `make build`   | `docker compose build --no-cache` |
| `make clean`   | Stop containers + remove volumes + delete `__pycache__`, `frontend/.next` |

### 5.2 Frontend `package.json`

| Command | What it does |
|---|---|
| `npm run dev`       | Next.js dev server (proxies `/api` to `API_URL`) |
| `npm run dev:mock`  | Same as above but `NEXT_PUBLIC_USE_MSW=true` (MSW handlers serve `/api`) |
| `npm run build`     | Production build (`next build`) |
| `npm run start`     | Production server (`next start`) |
| `npm run lint`      | ESLint via `next lint` |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test`          | Jest (`--passWithNoTests` until tests exist) |
| `npm run msw:init`  | One-off: copy MSW service worker to `public/` |

### 5.3 Backend one-off scripts (`backend/scripts/`)

| Script | What it does |
|---|---|
| `import_doctors_csv.py` | Bulk-import doctors from CSV. Idempotent on `registration_number`. Pushes to Postgres + Meili. Run from inside the container: `python scripts/import_doctors_csv.py path/to/file.csv` |
| `seed_shivani_demo.py`  | Idempotent seed for the "Shivani Khanna" reference patient (vitals, meds, appointments, prescriptions, lab reports, invoices). Used in QA + the May 26 hotfix smoke test. |
| `seed_pharmacy.py`      | Idempotent pharmacy MVP seed: 50 drugs across 12 therapeutic classes, 19 known interactions, 450 inventory batches (3 per drug × 3 hospitals), 12 counters. Demo edge cases: Atorvastatin Lipitor = 0 stock at Kanpur, Metformin low batch, Amoxicillin Syrup near-expiry. Called automatically at the end of `seed.py:main()` after hospitals seed. Standalone: `python seed_pharmacy.py` (preserves existing DB). |

### 5.4 Local-dev quick-start (no Docker)

```bash
# Backend
cd backend
python -m venv venv && source venv/Scripts/activate   # Windows
pip install -r requirements.txt
alembic upgrade head
python seed.py
uvicorn app.main:app --reload --port 8000

# Frontend (in a separate shell)
cd frontend
npm install
echo "API_URL=http://localhost:8000" > .env.local
npm run dev
```

---

## 6. Testing Coverage

### 6.1 Backend
- Framework: `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`).
- Coverage gate: `fail_under = 70` (configured in `pyproject.toml`,
  enforced by `make test`).
- Layout: 9 test modules under `backend/tests/` (see Architecture §27.1).
- Run: `make test` or `pytest -v --cov=app --cov-report=term-missing`.

### 6.2 Frontend
- Jest is wired up (`npm test`) but **no unit-test suite exists yet**.
- Quality bar today: `npm run typecheck` + `npm run lint` + manual
  smoke through each route group.
- MSW handlers (`frontend/mocks/handlers/*.ts`) provide repeatable
  data for manual QA without a live backend.

### 6.3 Known coverage gaps
- Caregiver subsystem (`routers/caregivers.py`, `services/caregiver_service.py`) — no pytest module yet; covered manually via the May 26 httpx smoke test embedded in this report's changelog.
- Health-insights LangGraph pipeline — no pytest module yet.
- Notifications + Billing services — no pytest module yet.
- Frontend — zero unit tests.

---

## 7. Known Issues, TODOs & Technical Debt

### 7.1 TODO / FIXME comments found in the codebase

| File | Line | Note |
|---|---|---|
| `backend/app/routers/caregivers.py` | ~42 | "TODO" — IP-address resolution will move behind a trusted-proxy helper (currently reads `X-Forwarded-For` directly). |
| `frontend/app/(portal)/portal/profile/page.tsx` | ~140 | "TODO" — withdrawing data-processing consent must route through a dedicated account-deletion flow (not yet built). |

### 7.2 Stubs / TODOs documented in `Architecture.md` §19.9 (caregiver out-of-scope)

| Area | Production work owed |
|---|---|
| Aadhaar OTP for minors | UIDAI integration with last-4 masking |
| ABDM / ABHA linking | Full ABDM gateway client + consent-artefact storage |
| Document upload (court order / birth cert) | S3 presigned-URL pipeline |
| Real DLT-registered SMS | MSG91 / Exotel + DLT template approval |
| Admin review panel | Pending-relationship approval UI |
| Minor-turns-18 cron | APScheduler job per spec §6.7 |
| Annual re-consent ping | APScheduler reminder job |
| `dependent_linked_devices` UI | Add / verify / remove screens |

### 7.3 Implementation gaps vs documentation

| Area | Gap |
|---|---|
| Nurse portal | UI complete, backend router (`/api/nurse/*`) **not implemented** — MSW mocks only |
| Patient `ai-summary` SSE endpoint | Legacy `GET /api/patients/{id}/ai-summary` still present; new code should use `POST /me/ai-insights/regenerate` |
| Grievance audit | Mutations log to `structlog` but not to `audit_logs` (path is not under `/api/patients/*`) |
| Aria `chat-stream` | Deprecated SSE endpoint still mounted for back-compat |
| Frontend Jest | Configured but zero suites — QA is `tsc --noEmit` + manual |

### 7.4 Known limitations
- Doctor listing pagination — backend supports it; UI omits paging controls on most surfaces.
- Meilisearch sync — re-run `seed.py` after bulk DB inserts; no streaming sync.
- Patient cache slot scoping (caregiver) — every page that hits `/api/patients/me/*` must include `acting ?? "self"` in its React Query key. Convention enforced by review; no lint rule.

### 7.5 Pre-existing TypeScript drift (not introduced by recent work)
- `frontend/app/(portal)/portal/page.tsx` — 6 implicit-`any` warnings on render helpers (lines 122, 156).
- `frontend/lib/i18n/hi.ts` — literal-type drift across every Hindi string (the type model insists the Hindi value equal the English literal). Tracked; not blocking.

### 7.6 Troubleshooting & Docker Hotfixes (May 26 2026)
- **Problem: Missing SQLite database file and "no such table" errors**
  - Standing up the backend container standalone (without `DATABASE_URL` set) causes the database layer to default to SQLite (`sqlite+aiosqlite:///./regency.db`). Since `*.db` is ignored in `.gitignore`, the database file went missing on fresh checkouts. Standalone docker containers running with default `Dockerfile` CMD did not run migrations on startup, causing backgrounds tasks to fail with: `sqlite3.OperationalError: no such table: operations_metrics`.
  - **Resolution**:
    1. Recreated and seeded `backend/regency.db` on the host by executing migrations and seed scripts inside the container against the SQLite target.
    2. Updated `backend/Dockerfile` CMD to execute `alembic upgrade head` before starting the `uvicorn` development server. Standalone runs will now auto-migrate SQLite, preventing missing table errors.
- **Problem: Frontend Next.js proxy connection refused in Docker**
  - Next.js development server loaded `frontend/.env.local` inside the container via volume mounts. This file defined `API_URL=http://localhost:8000`, causing client/server-side API calls inside the container to connect to loopback `127.0.0.1:8000` (refused), instead of routing to the `backend` container (`http://backend:8000`).
  - **Resolution**:
    1. Added `API_URL: http://backend:8000` to the `environment` section of the `frontend` service in `docker-compose.yml`. Docker system variables take precedence over `.env.local` inside Next.js/dotenv, ensuring correct routing.
- **Problem: Shivani Khanna Seeding Script Crash**
  - Running `backend/scripts/seed_shivani_demo.py` crashed if the patient record for mobile `6387675925` did not exist (since it assumed it was pre-registered) or if there was no GP doctor (general-medicine) in Kanpur city (since the database only has GP doctors in Gorakhpur and Lucknow).
  - **Resolution**:
    1. Modified `seed_shivani_demo.py` to check for Shivani's phone number and automatically register her User and Patient profiles if they do not exist.
    2. Removed the city constraint (`AND h.city='Kanpur'`) for the general-medicine doctor search so the script successfully matches reference GPs in Gorakhpur or Lucknow.

---

## 8. Delivery Summary / Changelog

Organised by milestone. Each line names the feature, files of record,
and the migration (if any) that landed it.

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
- ✅ Recreate and seed missing local SQLite database file — `backend/regency.db`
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

### M19.7 — Aria knowledge base sourced from regencyhealthcare.in (May 29 2026)

**Why** — The KB was deliberately demo-scoped (25 chunks, "what the repo delivers"), so questions like "address of Regency Lucknow?" or "where can I do dialysis?" hit the scope-guard fallback. Aria couldn't answer the most natural patient questions.

**Fix** — Fetched authoritative facts from `regencyhealthcare.in` (homepage, about-us, contact-us pages) and cross-verified with the seeded backend (`/api/hospitals`, `/api/specialties`).

**Changes**
- `backend/knowledge_base/regency_knowledge.md` — chunk count **25 → 33**.
  - **`RH-IDENTITY-001`** rewritten with verified founding year (1995), founder (Dr. Atul Kapoor — Founder & MD), tagline (*"Your Partner In Health For Life"*), network stats (1,000+ beds, 200+ super-specialists, 4,000+ staff, 60 lakh+ lives, "first multi-specialty tertiary care corporate hospital in Uttar Pradesh").
  - **`RH-EMERGENCY-001`** updated with verified network helpline (9228052805), toll-free ambulance (1800 123 1337), national emergency (112). Mentions every emergency-capable Regency facility.
  - **`RH-FACILITIES-001`** rewritten with the network overview: **6 hospitals + 1 satellite clinic across 4 cities**.
  - **8 new per-facility chunks** (1 per location) each carrying verified street address, helpline + local landline, email, accreditation, capacity, specialties on site:
    - `RH-FACILITY-KANPUR-T1` — A2, Sarvodaya Nagar (flagship, 1995, NABH)
    - `RH-FACILITY-KANPUR-T2` — A4, Sarvodaya Nagar (Cancer + GI, Tower-2)
    - `RH-FACILITY-KANPUR-RENAL` — 113/104A, Swaroop Nagar (dialysis + transplant, first kidney-dedicated hospital in UP)
    - `RH-FACILITY-KANPUR-SUPER` — 14/122, Opp. PPN Market (super-specialty OPD)
    - `RH-FACILITY-KANPUR-GOVIND` — 16/17, Block K, Govind Nagar
    - `RH-FACILITY-LUCKNOW` — Khurram Nagar Ring Road (2003, NABH)
    - `RH-FACILITY-GORAKHPUR` — Medical College Road (2010, info.gkp@regencyhealthcare.in)
    - `RH-FACILITY-KANNAUJ` — Kazi Tola, Kannauj (satellite OPD)
  - **`RH-SPECIALTIES-001`** expanded from ~12 specialties to the full 23 with city-availability hints + PET-CT mention + cross-reference to Renal Sciences specialty hospital.
  - Scope-contract note in the file header updated to reflect that the KB now covers **both real network facts AND demo platform features**.
- `backend/app/aria/prompts.py` — `EMERGENCY_RESPONSE` template (EN + HI) updated to use the verified **9228052805** helpline + **1800 123 1337** toll-free ambulance + **112** national, replacing the stale `0512-308111` number that had drifted from the real network helpline.

**Verified live** — restarted backend, BM25 retriever now reports `chunks_loaded: 33`. Sample answers (all returned with verified facts, zero hallucination):

| Question | Aria answers with |
|---|---|
| "Address of Regency Lucknow?" | "Khurram Nagar Ring Road, Lucknow, Uttar Pradesh" |
| "Where can I get cancer treatment?" | Tower-2, A4 Sarvodaya Nagar, with PET-CT + chemo + GI surgery |
| "गोरखपुर अस्पताल का पता क्या है?" | "Medical College Road, Gorakhpur, Uttar Pradesh" (Hindi) |
| "Who founded Regency?" | "Dr. Atul Kapoor in 1995, Founder & Managing Director" |
| "Ambulance number?" | 9228052805 + 1800 123 1337 toll-free + 112 (hard-route template) |
| "Where can I do dialysis?" | Regency Renal Sciences Hospital, 113/104A Swaroop Nagar, 0512 3501616 |
| "Does Regency do kidney transplant?" | Yes — Regency Renal Sciences specialty hospital |
| "How many beds at Lucknow? NABH?" | "~250 beds, NABH accredited" |

**Maintenance** — re-run the KB update if regencyhealthcare.in changes a phone number, opens a new facility, or adds a new specialty. The chunks are independently retrievable so individual updates don't require re-balancing.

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

**Why** — many Regency patients are semi-literate and can't fill the on-screen booking form. Voice is the right modality, but only if Aria stays out of the way while the patient is still composing. Two problems shipped together:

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

- System design → [`Architecture.md`](./Architecture.md)
- Quick-start + demo creds + Make commands → [`README.md`](./README.md)
- Aria knowledge source → `backend/knowledge_base/regency_knowledge.md`
- Customer-facing PRDs → project memory (not in-repo)

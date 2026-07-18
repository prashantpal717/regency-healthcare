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
caregiver is currently "acting for". See [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §3 (authentication + caregiver acting-for).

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

### 2.8 Billing & Payments programme (E1–E6)

> **Money:** every `*_paise` field and all invoice/payment money is integer
> **paise** (1 rupee = 100 paise). Format to rupees at the UI edge only.

**Patient billing reads (`routers/billing.py`)** — secured since E3: a token
is required; staff may read any patient, a patient only their own bills or a
dependent's (active caregiver relationship).

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/api/billing/patient/{patient_id}?status=`         | Patient / Staff | Invoice list |
| `GET` | `/api/billing/patient/{patient_id}/summary`         | Patient / Staff | Total billed / paid / outstanding |
| `GET` | `/api/billing/{invoice_id}`                         | Patient / Staff | Invoice detail + line items + payments |

**Billing config (`routers/billing_config.py`)** — `admin` / `finance` only
(`get_current_billing_admin`). The price catalogue (E2) + packages (E5).

| Method | Path | Purpose |
|---|---|---|
| `GET/POST` | `/api/billing/config/tariffs` · `PATCH /tariffs/{id}` | List / create / update tariffs |
| `GET` | `/api/billing/config/tariffs/{id}/quote?rate_plan_id=` | Resolved price + GST split |
| `GET/POST` | `/api/billing/config/rate-plans` · `PATCH /rate-plans/{id}` | Rate plans |
| `GET/PUT` | `/api/billing/config/rate-plans/{id}/rates` | List / upsert payer-specific rates |
| `GET/POST` | `/api/billing/config/payers` · `PATCH /payers/{id}` | Payers |
| `GET/POST` | `/api/billing/config/packages` | List / create packages (E5) |

**Billing desk (`routers/billing_portal.py`)** — `cashier` / `billing_exec` /
`finance` / `admin` (`get_current_billing_staff`). The operational desk (E4) +
IPD (E5).

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/billing/portal/dashboard?hospital_id=&date=` | Today's collection by method + outstanding |
| `GET` | `/api/billing/portal/day-close?date=&hospital_id=` | Collections grouped by method |
| `GET` | `/api/billing/portal/accounts?status=&q=&page=` | Account list (patient + balance) |
| `GET` | `/api/billing/portal/accounts/{id}` | Account detail (charges + payments + summary) |
| `POST` | `/api/billing/portal/accounts/{id}/charges` | Post an ad-hoc / tariff-priced charge |
| `POST` | `/api/billing/portal/accounts/{id}/invoice` | Generate invoice from uninvoiced charges |
| `POST` | `/api/billing/portal/accounts/{id}/collect` | Counter collection → receipt |
| `POST` | `/api/billing/portal/accounts/{id}/discount` | Discount (role-limited ceiling) |
| `POST` | `/api/billing/portal/accounts/{id}/refund` | Refund (negative payment) |
| `POST` | `/api/billing/portal/accounts/ipd` | Open an IPD account (E5) |
| `POST` | `/api/billing/portal/accounts/{id}/advance` | Collect a deposit/advance (E5) |
| `POST` | `/api/billing/portal/accounts/{id}/apply-package` | Apply a fixed-price package (E5) |
| `POST` | `/api/billing/portal/accounts/{id}/discharge` | Finalise + stamp discharge (E5) |
| `GET` | `/api/billing/portal/{tariffs,packages,payers,patients}` | Pickers for the desk |

**Insurance / TPA claims (`routers/billing_claims.py`)** — billing-staff gated.
Cashless claim lifecycle (E6).

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/billing/claims` | Raise a claim |
| `GET` | `/api/billing/claims?status=&account_id=` | Claim work queue |
| `GET` | `/api/billing/claims/{id}` | Claim detail + event history |
| `POST` | `/api/billing/claims/{id}/transition` | Advance (preauth/submit/query/approve/settle/deny) |

**Front-desk billing (`routers/front_desk.py`)** — `front_desk` / `admin`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/front-desk/billing` | Today's billable appointments + payment state |
| `POST` | `/api/front-desk/billing/collect` | Collect consultation fee → paid invoice (idempotent) |
| `GET` | `/api/front-desk/billing/invoice/{id}` | Printable invoice detail |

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
brief, SOAP, drug-interaction, discharge-summary). See [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §7 (AI subsystems)
covers the workflow shapes; the actual function definitions are
the authoritative contract — read `routers/doctor_portal.py`.

### 2.13 Operations / Grievance / Records / Health

Operations command centre (`routers/operations.py`, prefix `/api/operations`):

| Endpoint | Notes |
|---|---|
| `GET /dashboard?facility_id=` | **Combined command-centre payload** — metrics + active alerts + department loads for the facility, plus the cross-facility network band, in the frontend's wire shape (`key`/`trend`/`severity`; matches `OpsDashboardData` in `frontend/lib/api.ts`). One request per 30-s refresh. Extended panels (flow, ED, OT, service lines, finance) are optional in the contract — served by the MSW demo layer today; the UI hides absent sections. |
| `GET /metrics` · `/alerts` · `/department-load` (`?facility_id=`) | Per-resource lists in ORM naming (`metric_type`/`alert_level`) |
| `GET /stats` · `/facilities` | Platform-scoped aggregate stats + facility picker |

Alert lifecycle mutations (acknowledge / assign / resolve, HITL
recommendation decisions) exist only in the frontend MSW layer for the
MVP demo — backend persistence is a tracked follow-up.

For grievance / records / health, see the router table in
[`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §4.

### 2.14 Lab & Pathology portal (`routers/lab_portal.py`)

Prefix `/api/lab`. Auth: `admin` via `get_optional_user` (dedicated lab
roles are a later slice; audit rows attributed when a token is present).
The public status board is unauthenticated.

**Metrics & catalogue**
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/lab/metrics` | KPI strip (turnaround, pending, SLA) |
| `GET` | `/api/lab/display` | **Public** status board (no auth) |
| `GET` | `/api/lab/catalog` | Test catalogue |

**Orders, collection & send-out**
| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/lab/orders` | Create lab order |
| `GET`  | `/api/lab/orders` | Worklist |
| `GET`  | `/api/lab/orders/{order_id}` | Order detail / workspace |
| `POST` | `/api/lab/orders/{order_id}/collect` | Record sample collection |
| `POST` | `/api/lab/orders/{order_id}/home-collection` | Schedule home collection (L3-C) |
| `POST` | `/api/lab/orders/{order_id}/simulate` | Analyzer simulation feed (L2) |
| `GET`  | `/api/lab/home-collections` | Phlebotomy worklist (L3-C) |
| `POST` | `/api/lab/order-items/{order_item_id}/refer` | Referral / send-out (L3-C) |
| `GET`  | `/api/lab/order-items/{order_item_id}/result-form` | Result-entry form |
| `POST` | `/api/lab/order-items/{order_item_id}/results` | Enter results |

**Specimens**
| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/lab/specimens/accession` | Accession a specimen |
| `POST` | `/api/lab/specimens/{specimen_id}/reject` | Reject (with reason) |

**Validation & reporting** (HITL — results never auto-release)
| Method | Path | Purpose |
|---|---|---|
| `GET`  | `/api/lab/validations` | Sign-out queue |
| `GET`  | `/api/lab/reports/{report_id}/validation` | Validation canvas data |
| `POST` | `/api/lab/reports/{report_id}/validate` | Release after human sign-out |
| `POST` | `/api/lab/reports/{report_id}/autoverify` | Auto-verify (rules-passed) |
| `POST` | `/api/lab/reports/{report_id}/interpret` | AI interpretation (HITL edit surface) |
| `POST` | `/api/lab/analyzer/ingest` | Analyzer result ingestion |

**QC · Reagents · Histopathology · Audit**
| Method | Path | Purpose |
|---|---|---|
| `GET`  | `/api/lab/qc/materials` | QC materials |
| `POST` | `/api/lab/qc/runs` | Record a QC run (Westgard eval, L3-A) |
| `GET`  | `/api/lab/qc/materials/{material_id}/chart` | Levey-Jennings chart |
| `GET`  | `/api/lab/reagents` | Reagent lots + alerts (L3-B) |
| `POST` | `/api/lab/reagents` | Register reagent lot |
| `POST` | `/api/lab/reagents/{lot_id}/adjust` | Adjust lot quantity |
| `GET`  | `/api/lab/histopath` | Histopath/cytology cases (L3-E) |
| `POST` | `/api/lab/histopath` | Create case |
| `GET`  | `/api/lab/histopath/{case_id}` | Case detail |
| `PATCH`| `/api/lab/histopath/{case_id}` | Update case |
| `POST` | `/api/lab/histopath/{case_id}/report` | Issue case report |
| `GET`  | `/api/lab/audit` | Lab audit log |

Patient-facing lab views live under `routers/lab_reports.py` — see §2.5.

### 2.15 Front Desk / Reception (`routers/front_desk.py`)

Prefix `/api/front-desk`. Roles `front_desk` / `admin` (clinical roles
blocked). Billing endpoints also summarised in §2.8.

| Method | Path | Purpose |
|---|---|---|
| `GET`  | `/api/front-desk/today` | Reception dashboard (counts + per-doctor strip) |
| `GET`  | `/api/front-desk/patients` | Roster |
| `GET`  | `/api/front-desk/patients/search` | Search patients |
| `POST` | `/api/front-desk/patients` | Register patient (no-OTP) → `201` |
| `POST` | `/api/front-desk/book/opd` | OPD token; `is_walk_in` overrides booking guard → `overlap_warning` |
| `POST` | `/api/front-desk/book/slot` | Teleconsult slot (normal or forced) |
| `GET`  | `/api/front-desk/checkin` | Check-in board |
| `POST` | `/api/front-desk/checkin/{appointment_id}` | Arrival stamp (idempotent) |
| `GET`  | `/api/front-desk/billing` | Billing board |
| `POST` | `/api/front-desk/billing/collect` | Collect consult fee → invoice (idempotent), `201` |
| `GET`  | `/api/front-desk/billing/invoice/{invoice_id}` | Invoice detail |

### 2.18 Nurse portal + IPD (`routers/ipd_admissions.py`, `routers/nurse_portal.py`)

Prefixes `/api/ipd` (P0) and `/api/nurse` (P1–P4). Open backend paired with the
frontend `<AdminGuard allow={["nurse"]}>` (`get_optional_user` → audit user_id
when a token is present). Mutations write `audit_logs`; the AI handover draft is
HITL (never auto-persisted). Tables in [`database_schema.md`](./database_schema.md) §3.11.

| Method | Path | Purpose |
|---|---|---|
| `GET`  | `/api/ipd/wards` · `/beds` · `/bed-board` | Wards + live bed counts; beds (filter ward/status); ward→beds board (P0) |
| `GET`/`POST` | `/api/ipd/admissions` | List admissions / admit a patient (claims a bed) (P0) |
| `GET`  | `/api/ipd/admissions/{id}` | Admission detail (P0) |
| `POST` | `/api/ipd/admissions/{id}/transfer` · `/discharge` | Move bed / discharge + free bed (P0) |
| `GET`  | `/api/nurse/dashboard` | Ward board + metrics (admitted patients, latest vitals, overdue) (P1) |
| `GET`/`POST` | `/api/nurse/admissions/{id}` · `/{id}/vitals` | Patient + vitals history / record a reading (°F→C, `recorded_by=nurse`) (P1) |
| `GET`/`POST`/`PATCH` | `/api/nurse/tasks` · `/tasks/{id}` | Nursing tasks: list/create / transition state machine (P2) |
| `GET`/`POST` | `/api/nurse/handovers` · `/handovers/{id}/{submit\|acknowledge}` · `/handovers/ai-draft` | SBAR handover lifecycle + HITL AI draft (P2) |
| `GET`  | `/api/nurse/mar` · `/admissions/{id}/mar` | Ward-wide "meds due" round / per-patient MAR grid (P3) |
| `POST` | `/api/nurse/mar/{id}` | Sign off a dose: given/held/missed (held/missed need a reason) (P3) |
| `GET`/`POST`/`PATCH` | `/api/nurse/admissions/{id}/care-plan` · `/care-plan/{id}` | Care-plan list/add / mark open\|met\|cancelled (P4) |
| `GET`/`POST` | `/api/nurse/admissions/{id}/io` | Today's I/O + running balance / record an event (P4) |
| `GET`/`POST` | `/api/nurse/escalations` · `/admissions/{id}/escalate` · `/escalations/{id}/acknowledge` | List / raise (severity auto-graded from vitals) / acknowledge (P4) |

### 2.16 Auto-attached request headers (frontend → backend)

| Header | Source | Sent when |
|---|---|---|
| `Authorization: Bearer <jwt>` | Zustand `token` | Always when present |
| `X-Acting-For: <patient_uuid>`| Zustand `activeDependentId` | Set + path does NOT start with `/caregiver/` |
| `Content-Type: application/json` | Hard-coded | All requests |
| `X-Request-ID` (response only) | `RequestIDMiddleware` | Every response — quote in bug reports |

### 2.17 Example: book an appointment as a caregiver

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

### 2.19 Blood Bank portal (`routers/blood_bank.py`, prefix `/api/blood-bank`)

Staff endpoints use `get_optional_user` (RBAC via the frontend shell guard).
`me/*` are patient-JWT + caregiver-aware (`X-Acting-For`); `public/*` is
unauthenticated and PII-free.

| Method | Path | Purpose |
|---|---|---|
| GET   | `/metrics` | Dashboard KPIs + (component × group) stock grid + open requests |
| POST  | `/donors` · GET `/donors` · GET `/donors/{id}` · PATCH `/donors/{id}` | Register / search / detail (+ eligibility) / update |
| POST  | `/donors/{id}/defer` | Defer / reinstate (NABH deferral register) |
| POST  | `/donations` · GET `/donations` · GET `/donations/{id}` | Record collection / list / detail |
| POST  | `/donations/{id}/separate` | Split into component units (quarantine) |
| POST  | `/donations/{id}/screening` · `…/screening/review` | Enter ABO+TTI / **officer HITL** accept-reject |
| GET   | `/units` · POST `/units/{id}/discard` | FEFO inventory / wastage |
| POST  | `/requests` · GET `/requests` · GET `/requests/{id}` | Raise / list / detail (crossmatches + transfusions) |
| POST  | `/requests/{id}/reserve` | Auto-reserve ABO/Rh-compatible FEFO units |
| POST  | `/crossmatch/{id}/enter` · `…/review` · `…/issue` | Technician result / **officer HITL** / issue (+ charge) |
| POST  | `/transfusions/{id}/action` · `…/reaction` | start/complete/stop · adverse-reaction (haemovigilance) |
| GET   | `/analytics` · `/alerts` · `/export/{donors,stock,issues}` | Analytics / alerts / eRaktKosh-NABH CSV |
| POST/GET | `/camps` · GET `/camps/{id}` · PATCH `/camps/{id}/status` | Donation-camp CRUD + stats |
| GET   | `/public/availability` | **Public** group-wise stock + status (no PII) |
| GET   | `/me/card` · `/me/requests` | **Patient** donor card + request tracking (caregiver-aware) |

Error mapping is the standard `ValueError → 400`, `LookupError → 404`. Full
behaviour: `backend/ARCHITECTURE.md §13`.

---

### 2.20 Employee/HR & Workforce ERP (`routers/{hr,employee,payroll,credentialing,rostering,duty,locum,recruitment,hr_copilot,performance,training,onboarding,reimbursement,loan,exit_,attrition}.py`)

HR admin under `/api/hr/*` (role `hr_manager`/`admin`); payroll under
`/api/hr/payroll/*` (role `payroll_admin`/`finance`/`admin`); ESS under
`/api/employee/me/*` (any internal staff identity). Design:
`docs/employee-hr-erp-portal-design.md`.

**MVP core (S0–S4.2)**

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/hr/employees` · GET/PATCH `/hr/employees/{id}` | Directory (filter/paginate) · onboard · personal file (masked PII) · update |
| GET/POST | `/hr/departments` · `/hr/designations` | Org structure |
| POST/GET | `/hr/attendance` · `/hr/shifts` · `/hr/shift-assignments` | Record attendance · shifts · roster |
| GET/POST | `/hr/leave-types` · GET `/hr/leave/requests` · POST `/hr/leave/requests/{id}/decision` | Leave policy + approval queue (approve deducts balance) |
| GET/POST | `/hr/payroll/runs` · POST `/hr/payroll/runs/{id}/finalise` · GET `…/payslips` | Run/finalise payroll · payslips |
| GET | `/hr/payroll/runs/{id}/statutory` · `/hr/payroll/statutory-config` | Statutory summary (PF/ESIC/PT/LWF) + config |
| GET | `/hr/payroll/form16/{id}` · `/hr/payroll/24q` | TDS — Form 16 + 24Q |
| GET | `/hr/payroll/runs/{id}/ecr` · `…/esic` · `/hr/payroll/24q/export` · `…/form16/{id}/partb` | Statutory file exports (ECR/ESIC/24Q CSV/Form 16-B) |
| GET | `/employee/me/{dashboard,profile,attendance,roster}` · `/me/leave/{balances,requests}` · POST `/me/leave/requests`(+`/{id}/cancel`) · GET `/me/payslips`(+`/{id}`) · `/me/form16`(+`/partb`) | **ESS** — read profile/attendance/roster, apply leave, payslips, Form 16 |

**Phase 3 — healthcare moat (S1–S4)**

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/hr/credentialing/privileges` | Privilege catalogue (S1) |
| GET/POST | `/hr/credentialing/records` · POST `…/{id}/decision` | Credentialing dossiers · verify/reject (HITL) |
| GET/POST | `/hr/credentialing/grants` · POST `…/{id}/decision` | Privilege grants · grant/deny/revoke (**grant gated on verified record**) |
| GET/POST | `/hr/rostering/requirements` · POST `/hr/rostering/assign` · GET `/hr/rostering/safety` | Skill-mix policy · ward assign · per-shift safety (safe/understaffed/**unsafe**) (S2) |
| GET/POST | `/hr/oncall` · GET/POST `/hr/cme` · GET `/hr/cme/summary/{id}` | On-call rota · CME log · renewal-eligibility summary (S3) |
| GET/POST | `/hr/locum/engagements` · GET `…/{id}` · POST `…/{id}/decision` · POST `…/{id}/sessions` · POST `/hr/locum/sessions/{id}/pay` | Locum engagements (**activate gated on verified credentialing**) · sessions · pay (S4) |
| GET | `/employee/me/{credentialing,privileges,oncall,cme,locum}` | **ESS** — my credentialing/privileges (S1), on-call/CME (S3), locum (S4) |

**Phase 2 — talent lifecycle + AI (migrations 0045–0053)** — admin gated by
`get_current_hr`, ESS by `get_current_employee`; money in paise; AI drafts via
`get_llm_client` adopted only on HITL accept.

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/hr/recruitment/requisitions` · `/hr/recruitment/candidates` · POST `…/{id}/parse` · `…/{id}/parse/decision` | ATS requisitions + candidates · **AI résumé parse** (HITL accept/reject) |
| POST | `/hr/payroll/runs/{id}/anomalies/scan` · GET `…/anomalies` · POST `/hr/payroll/anomalies/{id}/decision` | Payroll anomaly scan (statistical + LLM) · acknowledge/dismiss (HITL) |
| GET/POST | `/hr/performance/cycles` · `/hr/performance/appraisals` · POST `…/{id}/summary` · `…/{id}/summary/decision` · `…/{id}/manager-review` | PMS cycles/appraisals · **AI summary** (HITL) · finalise |
| POST | `/employee/me/appraisals` · GET `/employee/me/appraisals` · POST `…/{id}/self-review` | **ESS** — my appraisals + self-review |
| GET/POST | `/hr/training/{courses,sessions}` · POST `/hr/training/nominate` · GET `/hr/training/records` · POST `…/records/{id}/complete` | L&D catalogue/sessions · nominate · mark complete |
| GET | `/employee/me/training` | **ESS** — my training records + renewal dates |
| GET/POST | `/hr/onboarding/cases` · POST `…/{id}/tasks` · `/tasks/{id}/{submit,verify}` · `…/{id}/complete` | Onboarding checklist · doc verify (HITL) · complete → **creates Employee** |
| GET/POST | `/hr/reimbursements` · POST `…/{id}/{approve,reject,pay}` · ESS `/employee/me/reimbursements` (+ `…/{id}/submit`) | Expense claims — ESS submit · HR approve(full/reduced)/reject/pay |
| GET/POST | `/hr/loans` · POST `…/{id}/{approve,reject,disburse}` · `/hr/loans/repayments/{id}/pay` · ESS `/employee/me/loans` (+ `…/{id}/cancel`) | Loans — ESS request · HR approve→disburse(schedule)→repay→close |
| GET/POST | `/hr/exits` · POST `/hr/exits/clearance/{id}` · `…/{id}/settlement` · `…/settlement/approve` · `…/{id}/complete` | Exit + **auto-FnF** (pulls loans + reimbursements) → Employee `exited` |
| POST | `/hr/attrition/scan` · GET `/hr/attrition/risks` · POST `…/{id}/action` · `…/{id}/decision` | Attrition scan + LLM briefing · **AI retention action** · acknowledge/dismiss (HITL) |

Error mapping is the standard `ValueError → 400`, `PermissionError → 403`,
`LookupError → 404`. Full behaviour: `backend/ARCHITECTURE.md §14`.

---


### 2.21 Inventory portal (`routers/inventory_portal.py`, prefix `/api/inventory`)

General (non-drug) supply chain (Phases 1–6). Reads use `get_optional_user`
(RBAC via the frontend `<AdminGuard>`); mutations require an inventory role
(`inventory_manager`/`store_keeper`/`procurement_officer`/`admin`). Drug stock
stays in the Pharmacy portal.

| Method | Path | Purpose |
|---|---|---|
| GET | `/summary` · `/alerts` | Dashboard KPIs · grouped at-risk lists (P1) |
| GET/POST | `/items` · GET/PATCH `/items/{id}` | Item master list (faceted) + create/update; live stock roll-up (P1) |
| GET/POST | `/stores` · GET `/batches` | Store hierarchy · FEFO batch stock (P1) |
| GET/POST | `/vendors` · GET/PATCH `/vendors/{id}` | Vendor master (P2) |
| GET/POST | `/goods-receipts` · GET `/goods-receipts/{id}` · POST `/parse-gs1` | GRN receiving (upserts batches, optional PO link) · GS1 scan-to-fill (P2) |
| GET/POST | `/indents` · POST `/indents/{id}/{approve,issue,cancel,reject}` | Requisition raise→approve(SoD)→issue (FEFO transfer) (P3) |
| GET/POST | `/stock-counts` · GET `/stock-counts/{id}` · PATCH `…/lines/{lineId}` · POST `…/complete` | Cycle count open→enter→complete (variance write-back) (P3) |
| GET | `/reorder-suggestions` | Below-reorder items + suggested qty (open-PO suppression) (P4) |
| GET/POST | `/purchase-orders` · GET `/purchase-orders/{id}` · POST `…/{approve,send,cancel}` | PO lifecycle (approve = SoD) (P4) |
| GET/POST | `/requisitions` · GET `/requisitions/{id}` · POST `…/{approve,reject,convert}` | Requisition → convert into a draft PO (P4) |
| GET/POST | `/returns` · GET `/returns/{id}` | Vendor returns (FEFO/specific-batch decrement) (P4) |
| GET | `/expiry-report` | Batches bucketed expired/≤7/≤30/≤90 days (P5) |
| GET/POST | `/recalls` · GET `/recall-trace` · POST `/recalls/{id}/close` | Recall (quarantines matching batches) + trace (locations + GRN provenance) (P5) |
| GET/POST | `/cold-chain` · POST `/cold-chain/{id}/resolve` | Excursion register (auto-quarantine) · release/discard (P5) |
| GET | `/controlled-register` | Schedule H1/X & NDPS movement ledger (P5) |
| GET | `/analytics` · `/digest` · `/reports/{valuation,expiry}.csv` | Analytics roll-up · daily digest · CSV exports (P6) |
| GET/POST | `/forecasts` · POST `/forecasts/generate` · `…/{id}/{accept,dismiss}` | **AI demand forecast (HITL)** — accept raises a draft requisition, never auto-orders (P6) |

Error mapping is the standard `ValueError → 400`, `PermissionError → 403`,
`LookupError → 404`. Full behaviour: `backend/ARCHITECTURE.md §15`.

---

### 2.22 Aria-Voice Command Centre (`routers/voice.py`, prefix `/api/voice`)

Two families. **Internal ingest** — shared secret `X-Voice-Ingest-Secret`
(not a JWT), idempotent on `call_sid`, used by the voicebot sidecar:

| Method | Path | Purpose |
|---|---|---|
| POST | `/calls/start` | Register a call (masks + hashes the caller number server-side; raw never stored) |
| POST | `/calls/{call_sid}/turn` | Append a transcript turn (+ optional latency / grounding metrics) |
| POST | `/calls/{call_sid}/end` | Close the call, derive duration, seed a `pending` analytics row |
| POST | `/health/heartbeat` | Agent-health snapshot |

**Dashboard reads** — role `command_centre`/`admin`:

| Method | Path | Purpose |
|---|---|---|
| GET | `/calls` | Paginated history (filters: `status`/`outcome`/`language`/`department`/`since`/`until`) |
| GET | `/calls/{id}` | Drill-down: transcript turns + post-call analytics + consent |
| GET | `/analytics/overview?window_days=` | KPIs + volume/peak/language/intent/sentiment series |
| GET | `/health` | Latest agent-health snapshot + derived alerts |
| GET | `/live` | Snapshot of currently-active calls |
| GET | `/live/stream?token=<jwt>` | SSE of live call events (JWT in query — the stream carries transcript text) |

Ingest fails closed (503) when `VOICE_INGEST_SECRET` is unset, 401 on mismatch.
Full behaviour: `backend/ARCHITECTURE.md §16`.

---

### 2.23 Feedback ecosystem (`routers/feedback.py`, prefix `/api/feedback`)

**Admin builder** — `get_current_admin`:

| Method | Path | Purpose |
|---|---|---|
| `GET`/`POST` | `/admin/questions` | Bilingual question bank (repeated code auto-bumps version) |
| `PATCH` | `/admin/questions/{id}` | Edit texts/domain/active (text locked once on a published template) |
| `GET`/`POST` | `/admin/templates` · `GET /admin/templates/{id}` | Versioned survey templates |
| `POST` | `/admin/templates/{id}/questions` | Attach a bank question (optional journey/drilldown `module` tag) |
| `POST` | `/admin/templates/{id}/publish` | **i18n-parity gate** — 422 names any question missing Hindi |
| `GET`/`POST` · `PATCH /{id}` | `/admin/trigger-rules` | Event → template wiring (delay, channel, frequency cap); `pulse_cycle` rules drive the employee pulse |
| `POST` | `/admin/events` | Manual event fire (demo/testing) |
| `GET` | `/admin/invitations` | Recent invitations |
| `GET`/`POST` · `PATCH /{id}` | `/admin/service-edges` | Provider→consumer scorecard graph edges |
| `GET` | `/admin/pulse/summary` · `/admin/scorecards/summary` | k-anonymous department aggregates (`FEEDBACK_K_MIN` floor) |
| `GET`/`POST` | `/admin/review-slates` · `GET /{id}` | 360 slates (published `three_sixty` template; one open per subject) |
| `POST` | `/admin/review-slates/{id}/raters` · `/{id}/approve` | Nominate raters; approve = auto-add graph raters + issue invitations |
| `POST` | `/admin/review-slates/{id}/synthesis/draft` · `/synthesis/decision` | **HITL** AI synthesis — pending until explicitly accepted |

**Public tokenised survey** — no login; the single-use token is the capability:

| Method | Path | Purpose |
|---|---|---|
| `GET`  | `/invitations/{token}` | Render payload (journey-filtered questions + held-back drilldowns); 404 unknown, 410 dead |
| `POST` | `/invitations/{token}/responses` | Submit (scale-aware validation; DPDP `consent_policy_version` required for patients; detractor auto-opens a grievance recovery item) |
| `GET`  | `/portal/invitations` | Patient JWT, caregiver-aware (`X-Acting-For`) — pending surveys for the dashboard card |

**Employee (ESS)** — staff JWT with a linked employee record (403 otherwise):

| Method | Path | Purpose |
|---|---|---|
| `GET`  | `/employee/invitations` | Pending pulse/scorecard/360 surveys |
| `GET`  | `/employee/colleagues` | Names-only picker for the high-five form |
| `GET`/`POST` | `/employee/recognitions` | Identified org-wide recognition feed (no self-fives) |
| `GET`  | `/employee/my-360` | Subject's own aggregates — anonymity floors (peer/cross-dept n≥3, upward n≥5); accepted synthesis only |

**Doctor** — `get_current_doctor`:

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/doctor/ops-flags` | Facility-support flag (category/severity/rating/note) → department signal; urgent or `patient_safety` also opens a grievance work item |
| `GET`  | `/doctor/digest?days=` | 30-day NPS + per-domain averages + specialty comparison + mandatory case-mix caveat (no verbatims) |

**Leadership XM** — role `leadership_analytics`/`admin`:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/xm/overview?days=` | Patient NPS · eNPS · ops score · response rate · recovery/SLA counts |
| `GET` | `/xm/matrix?days=` | Per-department pulse × scorecard × ops-flags × patient (k-anon carried through) |
| `GET` | `/xm/themes?days=` | Top negative themes (drill-down tags + implicit signals) |
| `GET` | `/xm/recovery-queue` | Open closed-loop work items with age + 72 h SLA flags |

Design: [`feedback-ecosystem-design.md`](./feedback-ecosystem-design.md); index: [`domains/feedback.md`](./domains/feedback.md).

---

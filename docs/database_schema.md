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


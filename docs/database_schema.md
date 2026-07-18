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
- One migration per feature/fix. Current head: **`0020_insurance_claims`**.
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
  | 0012 | `slot_block_columns` | Block-time columns on slots |
  | 0013 | `dual_mode_scheduling` | OPD-session + dual-mode availability tables |
  | 0014 | `appointment_checkin` | Nullable `appointments.checked_in_at` (front-desk) |
  | 0015 | `invoice_appointment` | Nullable `invoices.appointment_id` FK (front-desk billing) |
  | 0016 | `money_to_paise` | **Billing E1** — convert `invoices`/`invoice_line_items`/`payments` money columns `Float`→`Integer` **paise** |
  | 0017 | `billing_tariff_master` | **Billing E2** — `rate_plans`, `tariffs`, `tariff_rates`, `payers` |
  | 0018 | `billing_accounts_charges` | **Billing E3** — `billing_accounts`, `charges` + nullable `account_id` on invoices/payments |
  | 0019 | `ipd_and_packages` | **Billing E5** — `account_type`/admit/discharge on accounts, nullable `payments.invoice_id`, `packages`, `package_items` |
  | 0020 | `insurance_claims` | **Billing E6** — `insurance_claims`, `claim_events` |

---

### 3.8 Billing & Payments programme (migrations 0016–0020)

> **Money invariant:** every monetary column across the billing system is an
> **integer number of paise** (1 rupee = 100 paise) — never `Float`. Rupee
> formatting happens only at the UI edge (`formatINR`). See
> `app/services/billing/money.py` and `docs/billing-payments-portal-design.md`.

> **Tenancy:** every billing table carries a `tenant_id` defaulted to a single
> seeded tenant (`DEFAULT_TENANT_ID`) — multi-tenant-ready, isolation deferred.

| Table | Key columns | Purpose |
|---|---|---|
| `tariffs` | `code UNIQUE`, `name_en/hi`, `category` (TariffCategory: consultation/procedure/lab/investigation/radiology/bed/ot/nursing/consumable/package/pharmacy/service/other), `base_price_paise`, `hsn_sac`, `gst_rate`, `is_taxable`, `is_active` | Priced, GST-tagged catalogue of billable services — the single source of truth for prices (E2). |
| `rate_plans` | `code UNIQUE`, `name`, `is_default`, `is_active` | Named price lists; the default plan is self-pay (E2). |
| `tariff_rates` | `rate_plan_id FK`, `tariff_id FK`, `price_paise`, `effective_from/to` | Payer-specific, effective-dated price overrides; resolver falls back to `tariff.base_price_paise` (E2). |
| `payers` | `code UNIQUE`, `type` (PayerType: self_pay/tpa/insurer/corporate/government), `name`, `rate_plan_id? FK`, `credit_terms_days`, contact fields, `is_active` | Who settles the bill (E2). |
| `billing_accounts` | `account_number UNIQUE`, `patient_id FK`, `appointment_id? FK`, `encounter_id? FK`, `hospital_id? FK`, `payer_id? FK`, `rate_plan_id? FK`, `status` (open/finalised/closed/cancelled), `account_type` (opd/ipd/pharmacy), `admitted_at`, `discharged_at`, `advance_paise`, `created_by` | Per-visit/episode accrual container (E3, IPD in E5). |
| `charges` | `account_id FK`, `tariff_id? FK`, `source` (front_desk/pharmacy/opd/lab/ipd/manual), `description(_hi)`, `category`, `quantity`, `unit_price_paise`, `discount_paise`, `gst_rate`, `gst_paise`, `total_paise`, `invoice_id? FK`, `posted_by`, `is_reversed` | One posted, priced charge line; tariff-priced or ad-hoc (E3). |
| `packages` / `package_items` | `code UNIQUE`, `name_en/hi`, `category` (maternity/surgery/health_check/other), `price_paise`, `gst_rate`, `is_taxable`; items reference tariffs | Fixed-price bundles applied as one charge (E5). |
| `insurance_claims` | `claim_number UNIQUE`, `account_id FK`, `payer_id FK`, `patient_id FK`, `policy_no`, `member_id`, `preauth_no`, `payer_claim_no`, `status` (ClaimStatus: eligibility→preauth→submitted→queried→approved→settled\|denied), `claimed/approved/settled/disallowed/copay_paise`, `nhcx_payload JSON`, status timestamps | Cashless claim lifecycle; on settle posts an `insurance` payment to the account (E6). |
| `claim_events` | `claim_id FK`, `status`, `note`, `actor_id` | Append-only claim status history (E6). |

**Extended existing columns:** `invoices` + `payments` money columns are
integer paise (0016) and both gained nullable `account_id` (0018);
`payments.invoice_id` is nullable since 0019 (account-level deposits/advances).

---

### 3.9 Lab & Pathology programme (migrations 0021–0027)

Models in `app/models/lab_*.py` + `test_catalog.py`. The patient-facing
`lab_reports` table (§3.3) is **shared** — the portal extends it with
accession / validation / TAT / amendment columns rather than duplicating.

| Table | Key columns | Purpose |
|---|---|---|
| `test_catalog` / `test_panel_items` | `code`, `loinc_code`, `name_en/hi`, `department` (TestDepartment), `specimen_type`, `container_type`, `method`, `unit`, `reference_ranges JSON`, `critical_low/high`, `tat_minutes`, `tariff_id? FK`, `is_panel`, `requires_fasting`, `is_active`; panel items link `panel_id`→`component_id` | Orderable test/panel master with reference ranges + critical limits (L1). |
| `lab_orders` / `lab_order_items` | order: `patient_id FK`, `encounter_id?`, `ordered_by?`, `hospital_id?`, `account_id?` (billing link), `priority` (LabOrderPriority), `status` (LabOrderStatus), `collection_type`, `fasting_confirmed`, `scheduled_at`, `home_address`; item: `order_id FK`, `test_id FK`, `status`, `sla_target_seconds`, `queued_at`/`collected_at`/`received_at` | Order header + per-test line with SLA stamps (L1; home-collection L3-C). |
| `lab_specimens` | `order_id FK`, `barcode`, `accession_number`, `container_type`, `collection_site`, `collected_by/at`, `received_by/at`, `status` (SpecimenStatus), `rejection_reason` (SpecimenRejectionReason) | Specimen tracking + accession/reject (L1). |
| `lab_worklists` | `hospital_id FK`, `department` (TestDepartment), `analyzer_name`, `label_en/hi`, `is_active` | Bench/analyzer worklist grouping (L1–L2). |
| `analyzer_results` | `worklist_id?`, `barcode`, `protocol` (AnalyzerProtocol), `analyzer_name`, `raw_payload JSON`, `received_at`, `matched_order_id?`, `status` (AnalyzerResultStatus), `result_count`, `message` | Simulated analyzer ingestion + auto-match (L2). |
| `qc_materials` / `qc_runs` | material: `test_id FK`, `name`, `level`, `lot_number`, `target_mean`, `target_sd`, `unit`, `expiry_date`; run: `material_id FK`, `measured_value`, `z_score`, `status` (QcStatus), `westgard_flags JSON`, `run_by/at` | QC: Levey-Jennings inputs + Westgard rule outcomes (L3-A). |
| `reagent_lots` | `test_id?`, `name`, `lot_number`, `vendor`, `unit`, `quantity_on_hand`, `reorder_level`, `received_date`, `expiry_date`, `is_active` | Reagent lot traceability + reorder/expiry alerts (L3-B). |
| `histopath_cases` | `patient_id FK`, `order_id?`, `accession_number`, `specimen_type`, `clinical_history`, `gross_description`, `microscopic_description`, `diagnosis`, `status` (HistopathStatus), `pathologist_id?`, `reported_at` | Anatomic-pathology / cytology case workflow (L3-E). |

**Extended `lab_reports` columns (portal):** `lab_order_id?`,
`lab_order_item_id?`, `accession_number`, `validated_by/at`, `released_by`,
`tat_seconds`, `autoverified`, `ai_enriched`, `amended` + `amendment_reason`
/ `amended_by` / `amended_at` — release is HITL via the validation canvas.

---

### 3.10 Front Desk / Reception (migrations 0014–0015)

The Front Desk portal (M19.10) introduces **no tables of its own** — it
reuses `patients`, `appointments`, and `invoices`, plus two nullable
column additions:

| Migration | Change | Purpose |
|---|---|---|
| `0014` `appointment_checkin` | `appointments.checked_in_at` — nullable `DateTime(timezone=True)` | Reception arrival stamp; `NULL` = not yet checked in. Powers the idempotent check-in board. |
| `0015` `invoice_appointment` | `invoices.appointment_id` — nullable `Uuid` FK → `appointments.id` (index `ix_invoices_appointment_id`, FK `fk_invoices_appointment_id`) | Links a consult-fee invoice to its appointment; `NULL` for legacy/encounter invoices. Drives the billing board and makes `collect_fee` idempotent (one paid invoice per appointment). |

Booking, registration, and fee collection at the desk delegate to the
existing appointment / slot / billing services — see
[`docs/domains/appointment.md`](./domains/appointment.md) and
[`api_reference.md`](./api_reference.md) §2.15.

---

### 3.11 Nurse portal + IPD (migrations 0033–0037)

Models in `app/models/ipd.py` (P0) + `app/models/nursing.py` (P1–P4). The
patient-facing `vitals` table (§3.3) is **shared** — P1 extends it rather than
duplicating. All enums are VARCHAR (`native_enum=False`).

| Table | Key columns | Purpose |
|---|---|---|
| `wards` / `beds` | ward: `hospital_id FK`, `code`, `name_en/hi`, `ward_type` (WardType), `floor`, `is_active`, unique `(hospital_id, code)`; bed: `ward_id FK`, `bed_number`, `status` (BedStatus: vacant/occupied/cleaning/blocked), unique `(ward_id, bed_number)` | Bed-management units (P0). |
| `admissions` | `patient_id FK`, `hospital_id?`, `bed_id?`, `attending_doctor_id?`, `encounter_id?`, `billing_account_id?`, `status` (AdmissionStatus: admitted/discharged/cancelled), `admission_diagnosis`, `admitted_at`/`discharged_at`, `created_by?` | One in-patient episode — the shared IPD source of truth (P0). |
| `vitals` (extended) | + `temperature_c` (Numeric, Celsius), `notes` | P1 — nurse-captured °F converted to canonical Celsius; surfaces in the doctor IPD canvas. |
| `nursing_tasks` | `admission_id FK`, `patient_id FK`, `description`, `task_type` (NursingTaskType), `priority` (TaskPriority), `status` (NursingTaskStatus: pending/in_progress/completed/cancelled), `due_at?`, `assigned_to?`/`created_by?`, `started_at`/`completed_at`/`completed_by?` | Bedside task state machine (P2). |
| `shift_handovers` | `ward_id?`/`hospital_id?`, `shift` (HandoverShift), `from_nurse_id?`/`to_nurse_id?`, SBAR `situation`/`background`/`assessment`/`recommendation`, `status` (HandoverStatus: draft/submitted/acknowledged), `ai_assisted`, `submitted_at`/`acknowledged_at` | SBAR shift handover; `ai_assisted` flags a HITL AI draft (P2). |
| `medication_administrations` | `admission_id FK`, `patient_id FK`, `medication_id FK`, `drug_name`, `dose`, `route?`, `scheduled_at`, `status` (MARStatus: due/given/held/missed), `administered_at?`, `given_by?`, `reason?`/`notes?`, unique `(medication_id, scheduled_at)` | MAR — one scheduled dose; idempotent generation (P3). |
| `care_plan_items` | `admission_id FK`, `patient_id FK`, `category` (CarePlanCategory), `description`, `status` (CarePlanStatus: open/met/cancelled), `created_by?`, `met_at?` | Goal/intervention checklist (P4). |
| `intake_output_events` | `admission_id FK`, `patient_id FK`, `kind` (IOKind: intake/output), `event_type`, `volume_ml`, `recorded_at`, `recorded_by?`, `notes?` | Fluid I/O for running-balance charting (P4). |
| `clinical_escalations` | `admission_id FK`, `patient_id FK`, `attending_doctor_id?`, `severity` (EscalationSeverity), `reason`, `vitals_summary?`, `status` (EscalationStatus: open/acknowledged/resolved), `raised_by?`/`acknowledged_by?`/`acknowledged_at?` | Nurse→attending escalation; severity auto-graded server-side from latest vitals (P4). |

Endpoints in [`api_reference.md`](./api_reference.md) §2.18; feature detail in
[`features_delivered.md`](./features_delivered.md) §1.17.

---

### 3.12 Blood Bank portal (migrations 0038–0040)

Models in `app/models/blood_bank.py`. All enums are VARCHAR
(`native_enum=False`); blood groups stored as the display code (`A+`…`O-`).
Donors are a **separate entity** with an optional `patient_id` link.

| Table | Key columns | Purpose |
|---|---|---|
| `blood_donors` | `donor_code` (unique), `patient_id?`, `full_name`, `blood_group?`, `gender?`, `mobile?`, address, `weight_kg?`, `last_donation_date?`, `total_donations`, `status` (DonorStatus: active/deferred/blacklisted), `deferral_type`/`deferral_reason?`/`deferred_until?`, DPDP `consent_data_processing`+`_at`+`consent_policy_version`, `registered_hospital_id?` | Donor registry + deferral register (P0–1). |
| `blood_donations` | `donation_code` (unique), `donor_id FK`, `hospital_id?`, `donation_type`, `donation_date`, `bag_number?`, `blood_group?`, `volume_ml?`, pre-donation vitals (`hemoglobin`/`bp_*`/`pulse`/`weight_kg`/`temperature_c`), `status` (DonationStatus: collected/separated/completed/discarded), `camp_name?`, `camp_id?` (0040 FK), `collected_by?` | One whole-blood collection event (P0–1). |
| `blood_donation_screenings` | `donation_id FK` (unique), `abo_group?`, `hiv`/`hbsag`/`hcv`/`syphilis`/`malaria` (ScreeningResult: pending/non_reactive/reactive), `status` (ScreeningStatus: pending/entered/passed/failed), `tested_by?`/`tested_at?`, `reviewed_by?`/`reviewed_at?` | Confirmatory ABO + 5 mandatory TTI markers; `status` is the **officer HITL** release gate (P1). |
| `blood_units` | `unit_number` (unique), `donation_id FK`, `hospital_id?`, `component_type` (ComponentType), `blood_group`, `volume_ml?`, `collected_at`, `expiry_date` (component-specific), `status` (BloodUnitStatus: quarantine→available→reserved→crossmatched→issued→transfused / discarded / expired), `storage_location?`, `discard_reason?` | Issuable component unit — the inventory line item (P1). |
| `blood_requests` | `request_code` (unique), `patient_id FK`, `ordered_by?` (doctor), `hospital_id?`, `component_type`, `blood_group`, `units_required`, `priority` (RequestPriority), `indication?`, `status` (BloodRequestStatus), `required_by?`, `account_id?` (billing) | Clinical request for a recipient (P2). |
| `blood_crossmatches` | `request_id FK`, `unit_id FK`, `patient_id FK`, `method` (CrossmatchMethod), `result` (CrossmatchResult), `status` (CrossmatchStatus: pending/reviewed/rejected), `crossmatched_by?`/`_at?`, `reviewed_by?`/`_at?` | Unit-vs-recipient compatibility; `status` is the **officer HITL** issue gate (P2). |
| `blood_transfusions` | `transfusion_code` (unique), `request_id FK`, `unit_id FK`, `patient_id FK`, `status` (TransfusionStatus: issued/started/completed/stopped), `issued_by?`/`issued_at?`, `started_at?`/`completed_at?`, `administered_by?`, `charge_paise?` | Issued unit + bedside administration record (P2). |
| `transfusion_reactions` | `transfusion_id FK`, `patient_id FK`, `reaction_type` (ReactionType), `severity` (ReactionSeverity), `onset_at?`, `symptoms?`, `action_taken?`, `reported_by?`/`reported_at?` | Adverse-reaction / haemovigilance record (P2). |
| `blood_camps` | `camp_code` (unique), `name`, `hospital_id?`, `location?`, `organizer?`, `scheduled_date`, `target_units?`, `status` (CampStatus: planned/active/completed/cancelled) | Donation camp / drive; stats aggregate from `camp_id`-linked donations (P3b). |

Endpoints in [`api_reference.md`](./api_reference.md) §2.19; feature detail in
[`features_delivered.md`](./features_delivered.md) §1.23; design in
[`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §13.

---

### 3.13 Employee/HR & Workforce ERP (migrations 0028–0032 + 0041–0053)

Models in `app/models/{employee,attendance,leave,payroll,statutory,credentialing,rostering,duty,locum}.py`.
All enums are VARCHAR (`native_enum=False`); money is **integer paise**.
Statutory PII is minimised — Aadhaar/bank stored as last-4, PAN masked on read,
full numbers never persisted.

**MVP core (0028–0032)**

| Table | Key columns | Purpose |
|---|---|---|
| `departments` | `hospital_id FK`, `name_en`/`name_hi?`, `code?`, `is_active` | Org department scoped to a branch. |
| `designations` | `name_en`/`name_hi?`, `grade?`, `is_active` | Job title / grade band. |
| `employees` | `employee_code` (unique), `user_id?`/`doctor_id?` (link login + clinician), `full_name`, DOB/gender/blood/contact, `hospital_id FK`, `department_id?`/`designation_id?`/`reporting_manager_id?`, `employment_type` (EmploymentType), `status` (EmployeeStatus), join/exit dates, `qualifications` JSON, statutory IDs (`uan?`/`esic_number?`/`pan?` masked/`aadhaar_last4?`/`bank_*`), `tax_regime`+`declared_deductions_paise` (0032), `immunizations` JSON + `last_health_check?` (NABH HRM.9) | The NABH personal file — one row per person employed. |
| `employee_documents` | `employee_id FK`, `doc_type`, `title`, `file_url?`, `is_verified` | Attached document (by reference URL). |
| `employee_licenses` | `employee_id FK`, `license_type` (LicenseType), `license_number?`, `issuing_authority?`, `issued_on?`/`expires_on?`, `status` (LicenseStatus) | Professional registration/licence — powers the expiry tracker. |
| `shifts` · `shift_assignments` | shift: `name_en`, `code?`, `start_time`/`end_time`. assignment: `employee_id FK`, `shift_id FK`, `department_id?` (0042), `date`, unique `(employee_id,date)` | Named work windows + the roster. |
| `attendance_records` | `employee_id FK`, `date`, `status` (AttendanceStatus), `source`, `check_in?`/`check_out?`, `worked_minutes?`, `is_regularized`, `marked_by?` | One row per employee-day (unique `(employee_id,date)`). |
| `leave_types` · `leave_balances` · `leave_requests` | type: code/quota/paid/carry-forward. balance: `employee_id`,`leave_type_id`,`year`,`allocated`/`used`. request: dates, `days`, `status`, `approver_id?` | Leave policy, balances, apply→approve ledger. |
| `salary_structures` · `salary_components` | structure: `employee_id FK`, `ctc_monthly_paise`. component: `code`, `component_type` (earning/deduction), `calc_type` (fixed/percent_of_basic/percent_of_ctc), `amount_paise`/`percent` | Earnings model fed to the payroll run. |
| `payroll_runs` · `payslips` | run: `period_month`/`period_year`, `status` (draft→finalised→paid), totals (paise), `created_by?`. payslip: frozen `earnings`/`deductions`/`employer_contributions` JSON, gross/net/paid-days/LOP | Monthly run + frozen payslips (ESS-gated on finalise). |
| `statutory_configs` | `statute` (Statute: pf/esic/pt/lwf/tds), `state?`, `params` JSON (effective-dated, table-driven), `effective_from`, `is_active` | Rates/slabs as **data, not code**. |

**Phase 3 — healthcare moat (0041–0044)**

| Table | Key columns | Purpose |
|---|---|---|
| `clinical_privileges` | `code` (unique), `name_en`/`name_hi?`, `category` (PrivilegeCategory), `department_id?`/`specialty_id?`, `is_active` | Catalogue of grantable clinical privileges (S1). |
| `credentialing_records` | `employee_id FK`, `status` (CredentialingStatus: draft/under_review/verified/rejected/expired), `verified_qualifications` JSON, `primary_source_verified`, `reviewed_by?`/`reviewed_at?`, `valid_until?` | Per-clinician verification dossier; `valid_until` drives periodic re-verify (S1). |
| `privilege_grants` | `employee_id FK`, `privilege_id FK`, `status` (GrantStatus: requested/granted/denied/revoked/expired), `scope?`, `requested_by?`/`decided_by?`/`decided_at?`, `granted_on?`/`expires_on?` | Employee × privilege — grant gated on a current verified record (S1). |
| `staffing_requirements` | `department_id FK`, `shift_id FK`, `min_total`/`min_nurses`/`min_doctors`, `required_privilege_id?`, `is_active` | Per ward × shift skill-mix policy; drives the safety report (S2). |
| `on_call_assignments` | `department_id FK`, `employee_id FK`, `date`, `role` (OnCallRole: primary/backup/specialist), `contact_phone?`, unique `(department_id,date,role)` | On-call/emergency-duty rota (S3). |
| `cme_records` | `employee_id FK`, `title`, `provider?`, `category` (CmeCategory), `credits` (Float), `activity_date`, `license_type?`, `is_verified` | CME/CPD credit log tagged to a licence type → renewal eligibility (S3). |
| `locum_engagements` | `employee_id FK`, `department_id?`, `agency?`, `start_date`/`end_date?`, `rate_basis` (RateBasis), `rate_paise`, `status` (LocumStatus: proposed→credentialing→active→completed/cancelled), `created_by?`/`activated_at?` | Temporary-clinician engagement; activation gated on verified credentialing (S4). |
| `locum_sessions` | `engagement_id FK`, `date`, `units` (Float), `amount_paise` (rate × units; flat for `fixed`), `is_paid` | Worked session under an engagement — drives per-session pay (S4). |

**Phase 2 — talent lifecycle + AI (0045–0053)** — money in integer paise; AI
fields staged `pending` until a HITL accept.

| Table | Key columns | Purpose |
|---|---|---|
| `job_requisitions` | `hospital_id FK`, `title`, `department_id?`, `status`, `openings` | Open roles for the ATS (0045). |
| `candidates` | `requisition_id FK`, `full_name`, `parsed_fields` JSON, `stage`, `ai_parse_status` | Applicants; AI-parsed résumé fields adopted only via HITL (0045). |
| `payroll_anomalies` | `payroll_run_id FK`, `payslip_id?`, `employee_id FK`, `anomaly_type`, `severity`, `score`, `detail` JSON, `status` | Flagged payslip anomalies; acknowledge/dismiss HITL (0046). |
| `appraisal_cycles` | `name`, `period_label?`, `status`, `starts_on?`/`ends_on?` | A review period (0047). |
| `appraisals` | `cycle_id FK`, `employee_id FK`, `status` (self_review→manager_review→completed), `self_rating?`/`manager_rating?`/`overall_rating?`, `ai_summary_draft?`, `ai_summary_status` | One employee's appraisal; AI summary HITL. Feeds NABH `HRM.APPRAISAL` (0047). |
| `appraisal_goals` | `appraisal_id FK`, `title`, `weight`, `self_rating?`/`manager_rating?` | KRA/goal scored by employee then manager (0047). |
| `training_courses` | `title`, `category`, `is_mandatory`, `validity_days?` | Catalogue course with recurrence (0048). |
| `training_sessions` | `course_id FK`, `scheduled_on?`, `faculty?`/`venue?`, `capacity?`, `status` | A scheduled offering (0048). |
| `training_records` | `employee_id FK`, `course_id FK`, `course_title`, `is_mandatory`, `status`, `completed_on?`/`expires_on?` | Nomination → completion (computed expiry). Feeds NABH `HRM.TRAINING` (0048). |
| `onboarding_cases` | `full_name`, `hospital_id FK`, `status` (invited→in_progress→completed/withdrawn), `employee_id?` | Pre-join case; completion links the created Employee (0049). |
| `onboarding_tasks` | `case_id FK`, `title`, `category`, `assignee`, `status` (pending→submitted→verified/rejected), `document_name?` (label only) | Checklist item; documents human-verified (0049). |
| `reimbursement_claims` | `employee_id FK`, `category`, `total_paise`, `approved_paise?`, `status` (draft→submitted→approved/rejected→paid) | Expense claim (0050). |
| `reimbursement_items` | `claim_id FK`, `description`, `amount_paise`, `receipt_name?` (label only) | An expense line (0050). |
| `employee_loans` | `employee_id FK`, `loan_type`, `principal_paise`, `interest_rate` (flat), `tenure_months`, `emi_paise`, `outstanding_paise`, `status` (requested→approved→active→closed) | Loan/advance; flat-interest EMI (0051). |
| `loan_repayments` | `loan_id FK`, `installment_no`, `due_date?`, `amount_paise`, `status` (scheduled→paid) | One EMI instalment (0051). |
| `exit_cases` | `employee_id FK`, `exit_type`, `last_working_day?`, `status`, `settlement_status`, FnF snapshot (`*_paise`; `loan_recovery`/`reimbursement_payable` auto-pulled) | Exit + Full & Final settlement (0052). |
| `exit_clearance_items` | `exit_case_id FK`, `department`, `status` (pending→cleared/blocked) | Department clearance sign-off (0052). |
| `attrition_risks` | `employee_id FK`, `score`, `band` (low/medium/high), `factors` JSON, `recommended_action?`, `ai_action_status`, `status` (open/acknowledged/dismissed) | Heuristic flight-risk + AI retention action (HITL) (0053). |

Endpoints in [`api_reference.md`](./api_reference.md) §2.20; feature detail in
[`features_delivered.md`](./features_delivered.md) §1.24; design in
[`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §14 +
[`employee-hr-erp-portal-design.md`](./employee-hr-erp-portal-design.md).

---


### 3.14 Inventory portal (migrations 0054–0059)

Models in `app/models/inventory_portal.py` (one module). All enums are VARCHAR
(`native_enum=False`); money is integer **paise**. **Batch is the atomic stock
unit** — on-hand is summed from active `inventory_supply_batches`; no
denormalised counter. General (non-drug) supplies only; drug stock lives in the
Pharmacy tables (`inventory_batches` / `drug_master`).

| Table | Key columns | Purpose |
|---|---|---|
| `inventory_items` | `item_code` (unique), `barcode?` (unique), `name_en`/`name_hi?`, `category` (ItemCategory), `uom`, `pack_size`, `hsn_code?`, `gst_rate`, `reorder_point`/`min_stock`/`max_stock?`/`par_level?`, `abc_class?`, `is_cold_chain`/`is_controlled`/`track_expiry`, `default_cost_paise?`, `status` | SKU master, shared across locations (P1). |
| `inventory_stores` | `hospital_id FK`, `code` (unique per hospital), `name_en`/`name_hi?`, `store_type` (central/sub_store/ward/department), `parent_store_id?` (self-ref) | Per-hospital store hierarchy (P1). |
| `inventory_supply_batches` | `item_id FK`, `store_id FK`, `batch_number` (unique per item+store), `mfg_date?`, `expiry_date?`, `quantity_available`/`quantity_reserved`, `cost_price_paise?`/`mrp_paise?`, `status` (SupplyBatchStatus: active/quarantined/expired/recalled/consumed), `vendor_name?` | Atomic stock row; FEFO + recall base (P1). |
| `inventory_vendors` | `code` (unique), `name_en`/`name_hi?`, `gstin?`, `drug_license_no?`, `gln?`, contact, `lead_time_days?`, `is_active` | Supplier master (P2). |
| `inventory_goods_receipts` / `_lines` | header: `grn_number` (unique), `hospital_id`/`store_id`/`vendor_id?`/`po_id?` (0057), invoice, `total_value_paise`, `received_by?` · line: `item_id`, `batch_number`, `mfg/expiry`, `quantity`, costs, `supply_batch_id?` | GRN — receiving upserts batches (P2; PO link P4). |
| `inventory_indents` / `_lines` | header: `indent_number` (unique), `requesting_store_id`/`source_store_id`, `status` (IndentStatus), `priority`, SoD actors · line: `item_id`, `quantity_requested`/`_approved?`/`_issued` | Inter-store requisition → FEFO transfer (P3). |
| `inventory_stock_counts` / `_lines` | header: `count_number` (unique), `store_id`, `status` · line: `batch_id`, `system_qty`, `counted_qty?`, `variance?`, `reason_code?`, `applied` | Cycle count → variance write-back (P3). |
| `inventory_purchase_orders` / `_lines` | header: `po_number` (unique), `vendor_id`/`store_id`, `status` (PurchaseOrderStatus), `total_value_paise`, SoD actors · line: `item_id`, `quantity_ordered`/`_received`, `unit_cost_paise?` | PO to a vendor; receiving bumps received qty/status (P4). |
| `inventory_purchase_requisitions` / `_lines` | header: `requisition_number` (unique), `store_id`, `status` (RequisitionStatus), `po_id?` (on convert) · line: `item_id`, `quantity`, `suggested_vendor_id?` | Intent to procure → convert to PO (P4). |
| `inventory_vendor_returns` / `_lines` | header: `return_number` (unique), `store_id`/`vendor_id?`, `reason` (VendorReturnReason), `total_value_paise` · line: `item_id`, `batch_id?`, `quantity` | Return to vendor / debit note (FEFO/specific decrement) (P4). |
| `inventory_recall_notices` | `recall_number` (unique), `hospital_id?` (null = group-wide), `item_id?`, `batch_number`, `recall_class` (I/II/III), `status` (open/closed), `affected_batch_count`/`affected_quantity` | Recall + impact snapshot; quarantines matching batches (P5). |
| `inventory_cold_chain_excursions` | `hospital_id`/`store_id`, `item_id?`/`batch_id?`, `temperature_c` (Float), `breach_type` (high/low), `duration_minutes?`, `status` (open/released/discarded) | Temperature excursion register; auto-quarantine (P5). |
| `inventory_demand_forecasts` | `hospital_id`/`item_id`, `window_days`, `total_out`, `avg_daily_use` (Float), `on_hand`, `lead_time_days`, `suggested_order_qty`, `rationale?`, `status` (ForecastStatus: pending/accepted/dismissed), `requisition_id?` | AI reorder suggestion (HITL); accept raises a draft requisition (P6). |

`UserRole` gained `store_keeper`/`procurement_officer` in 0054 (VARCHAR, no
schema change). Endpoints in [`api_reference.md`](./api_reference.md) §2.21;
feature detail in [`features_delivered.md`](./features_delivered.md) §1.25;
design in [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §15.

---

### 3.15 Aria-Voice Command Centre (migration 0063)

| Table | Key columns | Notes |
|---|---|---|
| `voice_calls` | `call_sid` (unique), `stream_sid`, `caller_msisdn_masked`, `caller_hash` (salted SHA-256), `direction`, `language`, `status`, `outcome`, `department`/`hospital`, `turn_count`, `escalated`, `escalation_reason`, `consent_captured`/`_policy_version`/`_at`, `started_at`/`ended_at`/`duration_seconds` | One row per inbound call. **No raw caller number** stored (DPDP) — masked form + salted hash only. |
| `voice_call_turns` | `call_id` (FK), `seq`, `role` (caller/agent/grounding/system), `text`, `language`, `stt_confidence?`, `llm_ttft_ms?`, `tts_ttfb_ms?`, `grounding_source?` | Transcript + per-turn latency (latency fields null until per-turn capture is wired). |
| `voice_call_analytics` | `call_id` (FK, unique), `intent`, `intent_confidence`, `sentiment`, `sentiment_score`, `resolution`, `entities` (JSON), `flags` (JSON), `summary`, `unresolved_query?`, `provider`, `model_used`, `processing_status` (pending→processing→done/failed), `processed_at` | One post-call intelligence row; seeded `pending` at call-end, filled by the pipeline. |
| `voice_agent_health` | `ts`, `sarvam_{stt_latency,llm_ttft,tts_ttfb}_ms`, `sarvam_error_rate`/`status`, `exotel_webhook_ok`, `active_calls`, `uptime_seconds`, `rss_mb`, `tunnel_url`, `source` | Append-only health time-series. |

`UserRole` gained `command_centre` in 0063 (VARCHAR, no schema change).
Endpoints in [`api_reference.md`](./api_reference.md) §2.22; feature detail in
[`features_delivered.md`](./features_delivered.md) §1.26; design in
[`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §16.

---

### 3.16 Feedback ecosystem (migrations 0077–0079)

All in `backend/app/models/feedback.py`; enums stored as VARCHAR.

| Table | Purpose |
|---|---|
| `feedback_questions` | Versioned bilingual question bank (`code`+`version` unique; `text_en`/`text_hi`, scale type, CAHPS-style `domain`, population) |
| `survey_templates` | Versioned instruments (`micro`/`opd`/`ipd`/`pulse`/`three_sixty`/`scorecard`), lifecycle `draft→published→retired`, invitation timing defaults |
| `survey_template_questions` | Ordered attachment + journey/drilldown `module` tag + `is_required` |
| `feedback_trigger_rules` | Event → template wiring: delay, channel, per-rule frequency cap; `last_fired_at` cycle stamp for `pulse_cycle` rules (0078) |
| `feedback_invitations` | Single-use token, lifecycle `issued→reminded→completed\|expired\|cancelled`, respondent (patient/employee/doctor), nullable episode FKs (appointment/encounter/admission/grievance), frozen `context` JSON (journey modules, 360 subject/relation, scorecard subject) |
| `feedback_responses` | 1:1 with invitation; language, DPDP `consent_policy_version` + `consent_granted_at`, department/doctor attribution |
| `feedback_answers` | One per question: `score` \| `value_text` \| `value_json` (tags) |
| `feedback_signals` | Derived analytics grain — polymorphic subject, `source` `survey`/`grievance`/`voice`/`ops_flag`, sentiment/themes JSON |
| `service_relationships` | Provider→consumer department scorecard edges + `cadence_days` + `last_run_at` (0078) |
| `employee_recognitions` | Identified peer high-fives (0078) |
| `review_slates` | 360 slate per subject (optional `appraisal_cycles` link), lifecycle + HITL `synthesis_draft`/`synthesis_status` (0079) |
| `review_slate_raters` | Slate raters by relation (`self`/`manager`/`peer`/`upward`/`cross_department`) linked to invitations (0079) |

Endpoints in [`api_reference.md`](./api_reference.md) §2.23; feature detail in
[`features_delivered.md`](./features_delivered.md) §1.28; index in
[`domains/feedback.md`](./domains/feedback.md).

---

# Code Documentation Report — Regency Healthcare

Generated: 2026-05-24

## 1. Executive Summary

Added **structured Indian postal address** capture and **DPDP Act 2023 /
IT Act 2000 compliant consent flow** to patient onboarding:

- New alembic migration `0007_patient_address_and_consents.py` adds 7
  discrete address columns + 7 consent columns to `patients`.
- Registration endpoint now rejects requests without
  `consent_data_processing = true` (DPDP §6 — consent must be free,
  specific, informed, unambiguous).
- Address + consent fields surface on the register page, the profile
  page (edit + view), the API types, and EN + HI i18n.
- Marketing and ABDM consents are self-serviceable post-registration;
  withdrawing data-processing consent is intentionally routed through a
  future account-deletion flow (TODO).
- Architecture.md updated with §18 (Patient Address & DPDP Consent)
  including the compliance reminders.

## 2. Areas Scanned

| Area | Path | Role | Status |
|------|------|------|--------|
| Backend | `backend/alembic/versions/0007_patient_address_and_consents.py` | model/schema | Created |
| Backend | `backend/app/models/patient.py` | model/schema | Updated |
| Backend | `backend/app/schemas/patient.py` | model/schema | Updated |
| Backend | `backend/app/schemas/auth.py` | model/schema | Updated |
| Backend | `backend/app/services/auth_service.py` | service | Updated |
| Backend | `backend/app/services/patient_service.py` | service | Updated |
| Frontend | `frontend/lib/api.ts` | api-client | Updated |
| Frontend | `frontend/lib/i18n/en.ts` | i18n | Updated |
| Frontend | `frontend/lib/i18n/hi.ts` | i18n | Updated |
| Frontend | `frontend/app/(portal)/portal/register/page.tsx` | route/page | Updated |
| Frontend | `frontend/app/(portal)/portal/profile/page.tsx` | route/page | Updated |
| Docs | `Architecture.md` | docs | New §18 added |

## 3. Frontend Changes

### Components / Pages
- `register/page.tsx` — added `Address` and `Privacy & data consent`
  sections with explicit (not pre-ticked) checkboxes. The Create
  account button is disabled until the data-processing consent is
  granted.
- `profile/page.tsx` — added editable Address fieldset + DPDP consent
  fieldset (marketing + ABDM toggleable; data-processing read-only with
  policy version + timestamp shown).

### Hooks & State
- No new hooks. Local form state extended in both pages.

### API, Streaming & Auth
- `lib/api.ts` — new `PatientAddressInput` mixin extends
  `PatientRegisterRequest` + `PatientProfileUpdate`. `PatientProfile` +
  `BackendPatientProfile` + `toPatientProfile` carry address + consent
  fields end-to-end so the profile screen can pre-fill saved values
  without an extra round trip.

## 4. Backend Changes

### Migrations
- `0007_patient_address_and_consents.py` — adds 7 nullable address
  columns and 7 consent columns (with `server_default=false` on the
  booleans so legacy rows read as "not consented" rather than NULL).

### Routers
- No router signature changes — the existing
  `POST /api/auth/patient/register` and
  `PATCH /api/patients/me/profile` endpoints accept the extended
  payloads via their existing Pydantic schemas.

### Services
- `auth_service.register_patient` — raises `ValueError` when
  `consent_data_processing` is false, then persists the address fields
  + 3 consent flags + `consent_data_processing_at` /
  `consent_marketing_at` / `consent_abdm_sharing_at` timestamps +
  `consent_policy_version = "2026-05-v1"`.
- `patient_service.update_profile` — trims empty strings on the new
  address columns; stamps the corresponding `_at` column when a consent
  flag toggles; never writes to `consent_data_processing` here (a
  separate deletion flow handles that).

### Models & Schemas
- `app/models/patient.py` — 7 address columns + 7 consent columns added
  to `Patient`. Nullable where appropriate; `consent_data_processing`
  defaults to `False` with `nullable=False` so the column is always a
  concrete boolean.
- `app/schemas/patient.py` — new `PatientAddress` + `PatientConsents`
  models; `PatientProfile` + `PatientProfileUpdate` extended with
  address + consent fields. Module-level `DPDP_POLICY_VERSION` constant.
- `app/schemas/auth.py` — `PatientRegisterRequest` extended with 7
  address fields + 3 consent flags + `pincode` validator (4-10 digits).

## 5. Files Updated

| File | Change | Notes |
|------|--------|-------|
| `backend/alembic/versions/0007_patient_address_and_consents.py` | New migration | Adds 14 columns to `patients` |
| `backend/app/models/patient.py` | +14 columns | Address + DPDP consent tracking |
| `backend/app/schemas/patient.py` | +PatientAddress, PatientConsents, fields | Wire shape for profile + update |
| `backend/app/schemas/auth.py` | +address + 3 consents on register | Pincode + DPDP validator |
| `backend/app/services/auth_service.py` | Reject without consent, persist consents + timestamps + policy version | DPDP §6 enforcement |
| `backend/app/services/patient_service.py` | Trim address text; stamp consent `_at` columns on flip | Audit trail |
| `frontend/lib/api.ts` | PatientAddressInput, PatientProfile + transformer | Full end-to-end types |
| `frontend/lib/i18n/en.ts` + `hi.ts` | `portal.address.*` + `portal.consent.*` | Full EN + HI parity |
| `frontend/app/(portal)/portal/register/page.tsx` | Address + Consent sections, submit-button gating | Cannot register without data-processing consent |
| `frontend/app/(portal)/portal/profile/page.tsx` | Address + Consent edit fieldsets + read-through | Marketing/ABDM toggleable |
| `Architecture.md` | New §18 added | Includes compliance reminders |

## 6. Assumptions Captured

- Indian PIN code is 6 digits — validated client + server (`^\d{6}$`
  on the frontend, 4-10 digit range on the backend to allow
  international expansion later).
- `country` defaults to "India" — sensible default for the current
  three-city Regency footprint.
- Withdrawing data-processing consent is out of scope for this PR and
  requires a dedicated account-deletion flow (DPDP §12 right to
  erasure). Captured as a TODO in the service layer.
- ABDM consent only takes effect once the patient links their ABHA ID
  — captured here as intent, not as a live data-sharing trigger.
- Marketing consent applies to SMS / Email / WhatsApp channels; channel
  preferences are out of scope (single toggle in this PR).

## 7. Security Areas Documented

- **DPDP §6 — explicit consent gate** at registration; backend raises
  400 if not granted, frontend disables the submit button.
- **DPDP §6(5) — auditable consent timestamp** captured for every flag
  + the policy version pinned per row.
- **DPDP §11 — right to access** supported via the persisted policy
  version (future view can render the historical copy).
- **DPDP §12 — right to correction** supported via the existing PATCH
  endpoint; erasure flagged as future work.
- **IT Act §43A — reasonable security**: address values not logged at
  INFO; only the last 4 digits of mobile are logged.
- **Pre-ticked consent boxes forbidden** — verified that all 3
  checkboxes default to `false` in `EMPTY` form state.

## 8. Architecture.md Updated

- [x] Section added: **§18 Patient Address & DPDP Consent**
- [x] Address columns documented (18.1)
- [x] Consent columns + audit fields documented (18.2)
- [x] Registration → profile flow documented (18.3)
- [x] Full files-changed table (18.4)
- [x] Compliance reminders for future work (18.5)

## 9. Follow-Up Recommendations

- Build the **account-deletion flow** that withdraws
  `consent_data_processing`, archives the patient row, and anonymises
  visit history (DPDP §12).
- Add a **"see what I agreed to" view** on the profile that loads the
  policy text matching `consent_policy_version` and shows the original
  consent timestamps.
- Wire **per-channel marketing preferences** (SMS / Email / WhatsApp
  separately) once we have multiple opt-out paths.
- Add a **server-side audit log table** (`consent_events`) so every
  consent toggle (not just the latest state) is immutably recorded.
- Run a **one-time backfill** that prompts existing patients (created
  before this migration) to grant data-processing consent on their next
  login.

## 10. Verification Checklist

- [x] No business logic changed in untouched files
- [x] No secrets in comments
- [x] Comments explain intent (DPDP section references where relevant)
- [x] All public APIs and endpoints have contract comments
- [x] Auth + role checks documented
- [x] LLM streaming + HITL behaviour unchanged
- [x] i18n keys added in both `en.ts` and `hi.ts`
- [x] Architecture.md updated (§18 added for the new feature)
- [x] Report reflects actual files changed
- [x] `cd frontend && npx tsc --noEmit` — zero errors in any changed
  file (`register/page.tsx`, `profile/page.tsx`, `lib/api.ts`).
  Only the pre-existing literal-type drift in `hi.ts` (carried over
  from prior work) remains.
- [x] Alembic migration applied cleanly:
  `0006_patient_ai_summary → 0007_patient_address_and_consents`.

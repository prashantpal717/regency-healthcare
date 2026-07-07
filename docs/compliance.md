# Compliance — Regency Healthcare

**Scope:** DPDP Act 2023 + IT Act 2000 posture as **actually implemented**
in this repo. Every "Implemented" row below is traceable to code. Items
the standards ask for but the codebase does **not** yet implement are
listed explicitly as **gaps** — they are not claimed as done.

> Source of truth is implementation. If this doc and the code ever
> disagree, the code wins — fix the doc (or the code) rather than leave a
> false claim. Last verified: 2026-06-04.

> **Standards scope (verified by repo-wide search, 2026-07-07):** this doc
> covers DPDP + IT Act only. ABDM/ABHA is a consent flag + stubs (§6).
> NABH has implemented *evidence surfaces* — the HR "NABH HRM evidence
> pack" (`/hr/nabh`, `routers/nabh.py`) and the lab's NABL-style print
> layout — but no compliance-mapping doc. **No NMC or CDSCO
> implementation or mapping exists anywhere in this repo** — do not
> assume one from older briefs.

---

## 1. At-a-glance status

| Control | Status | Evidence |
|---|---|---|
| Consent capture (timestamp + policy version) | ✅ Implemented | `app/schemas/patient.py:DPDP_POLICY_VERSION = "2026-05-v1"`; `auth_service.register_patient`; `patients` consent columns |
| Consent enforcement on PHI reads | ✅ Implemented | `app/middleware/consent.py` (`ConsentMiddleware`) |
| Audit logging on PHI mutations | ✅ Implemented | `app/middleware/audit.py` (`AuditMiddleware`) + `audit_logs` table |
| Caregiver consent (OTP) + separate audit | ✅ Implemented | `caregiver_service.write_audit()` → `caregiver_audit_log` |
| Role-based access control | ✅ Implemented | `UserRole` enum + `get_current_*` dependencies + frontend guards |
| Request correlation (log ↔ audit) | ✅ Implemented | `RequestIDMiddleware` (`X-Request-ID`) |
| ABDM / ABHA data sharing | 🟡 Consent flag only | `consent_abdm_sharing` captured; gateway linking is a **stub** |
| Data retention / purge schedule | ❌ Gap | no retention job or policy in code |
| Formal data classification | ❌ Gap | no classification scheme documented/encoded |
| Incident-response runbook | ❌ Gap | no runbook in repo |
| Breach notification workflow | ❌ Gap | not implemented |

---

## 2. Consent (DPDP Act 2023)

### Implemented
- **Registration consent** — patient sign-up captures three explicit
  consents: data-processing (required), marketing (optional), ABDM sharing
  (optional). Each stores a `_at` timestamp and the **policy version**
  (`consent_policy_version`). Columns on `patients`:
  `consent_data_processing[_at]`, `consent_marketing[_at]`,
  `consent_abdm_sharing[_at]`, `consent_policy_version`, `abdm_sharing_at`.
- **Policy versioning** — `DPDP_POLICY_VERSION` (`app/schemas/patient.py`,
  currently `"2026-05-v1"`) is pinned at every capture. Bumping it requires
  shipping new copy **and** retaining the old version for "what did I agree
  to" requests.
- **Purpose-scoped consent ledger** — the `consents` table records
  `purpose`, `version`, `granted_at`, `expires_at`, `withdrawn_at`,
  `ip_address` (HIPAA-style, purpose-scoped).
- **Enforcement** — `ConsentMiddleware` intercepts
  `/api/patients/{id}/...`; if no active `medical_care` consent row exists
  it returns **403** before the handler runs. On lookup/DB errors it is
  **fail-open** (degrades to allow rather than hard-fail the request) — a
  deliberate availability trade-off, documented in
  `backend/ARCHITECTURE.md §2`.
- **Caregiver consent** — a caregiver relationship requires explicit OTP
  consent from the dependent's phone before "acting-for" is permitted;
  validated server-side via `get_active_patient_id`.

### Gaps
- **Consent withdrawal** for data-processing must route through an
  account-deletion flow that does not yet exist (`docs/known_issues.md`
  §7.1 — `portal/profile/page.tsx` TODO).
- **Annual re-consent** ping for elder-dependent relationships is a
  planned APScheduler job, not yet implemented.

---

## 3. Audit logging (IT Act 2000 / accountability)

### Implemented
- `AuditMiddleware` writes an append-only `audit_logs` row for every
  request under `/api/patients/*`. Write is **best-effort**: on failure it
  logs a warning and never blocks the request (the structured log line
  still captures the event).
- `audit_logs` columns: `user_id`, `action`, `resource_type`,
  `resource_id`, `ip_address`, `user_agent`, `request_id`, `timestamp`,
  `metadata_` (JSON; **note the trailing underscore** — DB column is
  `metadata`).
- Non-`/api/patients/*` mutations write explicit audit rows via helper
  (`pharmacy_service._audit()`, lab portal audit, etc.).
- Caregiver mutations write to a **separate** `caregiver_audit_log` table
  carrying DPDP-§8(6)-specific fields, via
  `caregiver_service.write_audit()`.
- `RequestIDMiddleware` stamps a UUID per request and correlates the
  structured log line with the audit row.

### Gaps
- **Grievance** mutations log to `structlog` but not to `audit_logs`
  (path is outside `/api/patients/*`) — `docs/known_issues.md` §7.3.
- No tamper-evidence (hash chaining / WORM storage) on `audit_logs` beyond
  append-only convention.

---

## 4. Role-based access control

### Implemented
- **Backend roles** (`UserRole`, `app/models/user.py`, stored as VARCHAR
  via `native_enum=False`): `patient`, `doctor`, `admin`, `nurse`,
  `pharmacist`, `senior_pharmacist`, `inventory_manager`, `front_desk`.
  Billing roles `cashier` / `billing_exec` / `finance` are used by the
  billing programme (E4) and seeded staff accounts.
- **Backend gating** via dependencies: `get_current_patient`,
  `get_current_doctor`, `get_current_admin`, `get_active_patient_id`
  (caregiver-aware), `get_optional_user` (kiosk/anonymous attribution).
- **Frontend gating**: `<AdminGuard allow={[...]}>` per admin/lab page,
  `FrontDeskGuard` for `(frontdesk)`, `DoctorShell`/`useRequireAuth` for
  doctor/patient. Public pages import no auth.

### Known drift
- Frontend `StaffRole` enum (`lib/store.ts`) lags the backend — it does
  not yet type `senior_pharmacist` / `inventory_manager`; role-aware UI
  (senior-approval inbox) is pending (`docs/known_issues.md` / changelog
  "Outstanding").

---

## 5. PHI handling & data minimisation

### Implemented
- Patient data referenced by UUID; scoped CLAUDE.md rules mandate masking
  PII in logs and responses, and forbid PII in code/comments/examples.
- Caregiver "acting-for" carries no URL change — `X-Acting-For` header is
  validated against an active relationship, so PHI access is always
  authorised server-side.
- Money/identifiers, not free-text PHI, flow through audit metadata.

### Gaps
- No automated PII redaction layer — masking is convention enforced by
  review, not by a lint rule or middleware.

---

## 6. ABDM / ABHA

- **Consent captured**: `consent_abdm_sharing` (+ `_at`) and a caregiver
  `can_link_abha` flag exist.
- **Not implemented**: the ABDM gateway client, ABHA linking, and
  consent-artefact storage are **stubs** (`features_delivered.md` §1.12;
  `caregiver_service.py` "future ABDM linking"). Do not represent ABDM
  integration as live.

---

## 7. Outstanding compliance gaps (tracked, not implemented)

These are required for a production healthcare deployment and are **not**
in the codebase today. Listed here so the gap is explicit and owned:

1. **Data retention & purge** — no retention policy, no purge job.
2. **Data classification** — no formal scheme (PHI vs operational vs
   public) encoded or documented.
3. **Incident response & breach notification** — no runbook, no workflow.
4. **Security controls baseline** — secrets management, encryption-at-rest
   posture, and key rotation are environment concerns not documented here.
5. **Aadhaar OTP for minors**, **DLT-registered SMS**, **document-upload
   (court order / birth cert) pipeline** — caregiver production work owed
   (`docs/known_issues.md` §7.2).

---

## 8. Cross-references

- Hard rules → root [`CLAUDE.md`](../CLAUDE.md)
- Middleware stack + fail-open rationale → [`backend/ARCHITECTURE.md §2`](../backend/ARCHITECTURE.md#2-middleware-stack)
- Auth + caregiver acting-for → [`backend/ARCHITECTURE.md §3`](../backend/ARCHITECTURE.md#3-authentication)
- Consent/audit cross-cutting → [`backend/ARCHITECTURE.md §11`](../backend/ARCHITECTURE.md#11-cross-cutting-concerns)
- Known gaps & TODOs → [`docs/known_issues.md`](./known_issues.md)

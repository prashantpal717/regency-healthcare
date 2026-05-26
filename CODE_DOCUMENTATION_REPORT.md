# Code Documentation Report — Regency Healthcare

Generated: 2026-05-26

## 1. Executive Summary

Two bug-fix sprints on top of the caregiver subsystem delivered the day
before, plus a full documentation refresh:

1. **Caregiver context-switching wiring** — the dropdown in the patient
   header now actually swaps the data shown across every portal
   surface. Adds an `X-Acting-For: <patient_uuid>` header on every API
   call, a server-side `get_active_patient_id` dependency that
   validates the relationship, and a sticky `ManagingBanner` so the
   caregiver always knows whose records they're looking at.
2. **Data-leak hotfix** (migration 0010 + auth/service hardening) —
   resolves a critical bug where adding a dependent whose phone
   matched the caregiver's own number produced two `Patient` rows
   sharing one `user_id`, which then crashed `auth_service`'s 1:1
   lookups and blanked out vitals / medications / appointments /
   prescriptions in the caregiver's own portal.
3. **Cache-slot-per-context** — every `["portal", *]` React Query key
   now includes the active dependent id so switching profiles can
   never replay the previous profile's data while the new fetch is
   in-flight.

Documentation: `Architecture.md` updated (§1 layout, §3 auth, §5
state, §8 debugging, §19.2 schema, new §19.11 acting-for wiring),
`README.md` rewritten to match the current stack and demo creds, and
this report regenerated.

No existing patient-portal, doctor-portal, Aria, or operations
features were modified.

## 2. Areas Scanned

| Area | Path | Role | Status |
|------|------|------|--------|
| Backend | `backend/app/dependencies.py` | auth/security | Updated — added `get_active_patient_id` |
| Backend | `backend/app/services/auth_service.py` | auth/security | Updated — 3 sites switched to "oldest patient wins" |
| Backend | `backend/app/services/caregiver_service.py` | service | Updated — never reuse caregiver's User; phone in `emergency_contact`; OTP fallback |
| Backend | `backend/app/routers/patients.py` | router/controller | Updated — `/me/*` now uses `get_active_patient_id` |
| Backend | `backend/app/routers/appointments.py` | router/controller | Updated — `/mine` + `POST /` use `get_active_patient_id` |
| Backend | `backend/app/models/patient.py` | model/schema | Updated — `user_id` nullable |
| Backend | `backend/app/schemas/patient.py` | model/schema | Updated — `PatientProfile.user_id` nullable |
| Backend | `backend/alembic/versions/0010_patient_user_id_nullable.py` | migration | Created |
| Frontend | `frontend/lib/api.ts` | api-client | Updated — auto-attach `X-Acting-For` |
| Frontend | `frontend/lib/store.ts` | store | Verified — `activeDependentId/Name` slice (no change today) |
| Frontend | `frontend/components/caregiver/ProfileSwitcher.tsx` | component | Updated — `switchToDependent` with cross-cache invalidation |
| Frontend | `frontend/components/patient/shell/PatientShell.tsx` | component | Updated — added `ManagingBanner` |
| Frontend | `frontend/app/(portal)/portal/page.tsx` | route/page | Updated — `acting ?? selfPatientId` + cache-key suffix |
| Frontend | `frontend/app/(portal)/portal/vitals/page.tsx` | route/page | Updated — cache-key suffix |
| Frontend | `frontend/app/(portal)/portal/medications/page.tsx` | route/page | Updated — cache-key suffix |
| Frontend | `frontend/app/(portal)/portal/appointments/page.tsx` | route/page | Updated — cache-key suffix |
| Frontend | `frontend/app/(portal)/portal/records/page.tsx` | route/page | Updated — cache-key suffix |
| Frontend | `frontend/app/(portal)/portal/prescriptions/page.tsx` | route/page | Updated — `acting ?? selfPatientId` for URL patientId |
| Frontend | `frontend/app/(portal)/portal/billing/page.tsx` | route/page | Updated — `acting ?? selfPatientId` |
| Frontend | `frontend/app/(portal)/portal/reports/page.tsx` | route/page | Updated — `acting ?? selfPatientId` |
| Docs | `Architecture.md` | docs | Updated — §1, §3, §5, §8, §19.2 revised; new §19.11 added |
| Docs | `README.md` | docs | Rewritten to reflect actual stack + caregiver subsystem + real OTP flow |
| Docs | `CODE_DOCUMENTATION_REPORT.md` | docs | Regenerated (this file) |

## 3. Frontend Changes

### Components
- `PatientShell.tsx` — new `ManagingBanner` sub-component. Sticky
  amber strip rendered immediately under the header, but only when
  `activeDependentId` is set. Two jobs: persistent visual reminder
  that the data shown belongs to the dependent, and one-click exit
  via "Back to my profile" (which also invalidates every portal
  cache slot).
- `ProfileSwitcher.tsx` — `switchToDependent()` helper centralises
  the swap-context-then-invalidate pattern. Invalidates `["portal"]`,
  `["billing"]`, `["lab-reports"]`, `["prescriptions"]`,
  `["notifications"]`, `["appointments"]` then routes to `/portal`
  so every page re-mounts in the new context.

### Hooks & State
- `useAppStore` slice — `activeDependentId` + `activeDependentName`
  (unchanged from yesterday). Verified: reset on `clearAuth()` and
  *not* in `partialize`, so a tab close or sign-out wipes it.

### API, Streaming & Auth
- `lib/api.ts` — both `request<T>()` and `requestWithMeta<T>()`
  attach `X-Acting-For: <activeDependentId>` to every outbound
  request. Header is suppressed for `/caregiver/*` paths so the
  caregiver-management endpoints always run against the signed-in
  user's own identity (not the dependent they're managing).

### Cache-slot-per-context
Every portal page query now embeds the active context in its React
Query cache key:

```tsx
const acting = useAppStore((s) => s.activeDependentId);
useQuery({ queryKey: ["portal", "vitals", acting ?? "self"], … });
```

Applied to: vitals, medications, appointments, records, dashboard.
Pages that take `patient_id` in the URL (billing, lab reports,
prescriptions) already keyed on `patientId` — updated to read
`acting ?? selfPatientId` so the same key automatically pivots
with the context.

## 4. Backend Changes

### Routers
- `routers/patients.py` — every `/me/*` endpoint now uses
  `patient_id: UUID = Depends(get_active_patient_id)` instead of
  reading `user.patient_id` directly. Touches `/me`, `/me/dashboard`,
  `/me/vitals`, `/me/medications`, `/me/records`, `/me/appointments`,
  `/me/profile`, `/me/ai-insights/regenerate`.
- `routers/appointments.py` — `/appointments/mine` and
  `POST /api/appointments` switched to the same dependency, so a
  caregiver acting as a dependent books on the dependent's record.

### Services
- `services/auth_service.py` — three `Patient`-by-`user_id` lookups
  (`verify_otp`, `refresh_access_token`, `_get_or_create_user`)
  changed from `scalar_one_or_none()` to `order_by(Patient
  .created_at.asc()).limit(1).scalars().first()`. The oldest
  Patient always wins, which by construction is the caller's self-
  Patient. Defends against legacy data where two Patient rows
  shared one user_id before migration 0010.
- `services/caregiver_service.py`
  - `add_dependent` — never reuses the caregiver's User row for a
    dependent. If the supplied phone matches the caregiver, the
    dependent Patient is created with `user_id=NULL`. If the phone
    matches a different existing User, that User is attached. If
    the phone is brand new and distinct, a fresh User is minted.
    The dependent's phone is always stored in
    `Patient.emergency_contact["phone"]` so downstream flows can
    reach them regardless of whether they own a `User`.
  - `request_consent_otp` / `verify_consent_otp` — fall back to
    `Patient.emergency_contact["phone"]` when the dependent has no
    `User` row, so the consent OTP flow works for the
    `user_id=NULL` dependents created post-fix.

### Models & Schemas
- `models/patient.py` — `user_id: Mapped[Optional[uuid.UUID]] =
  mapped_column(..., nullable=True, ...)`. Inline comment explains
  the constraint relaxation and points at `caregiver_service` for
  the prevention side.
- `schemas/patient.py` — `PatientProfile.user_id: UUID | None =
  None`. Required for `/me` responses to serialise dependents
  pulled via X-Acting-For.

### Migrations
- `alembic/versions/0010_patient_user_id_nullable.py` — `batch_
  alter_table("patients")` to relax `user_id` to NULL-able on
  SQLite + a follow-up `UPDATE patients SET user_id = NULL WHERE
  id IN (SELECT dependent_patient_id FROM caregiver_relationships)`
  to backfill every existing dependent. Downgrade re-tightens
  NOT NULL — would fail if dependents are still null, by design.

### AI / Auth / Cache / Jobs
- `dependencies.py` — new `get_active_patient_id(request,
  user=Depends(get_current_patient)) -> UUID` dependency.
  - Header missing → returns `user.patient_id`.
  - Header malformed → HTTP 400.
  - Header equals caller's own patient_id → returns own (no-op).
  - Otherwise → loads + validates an `active` caregiver
    relationship via `_load_active_relationship_by_patient`;
    returns the dependent's UUID. `PermissionError` → HTTP 403.
- Local imports for `caregiver_service` to avoid a circular at
  module load time. Documented inline.

## 5. Files Updated

| File | Change | Notes |
|------|--------|-------|
| `backend/app/dependencies.py` | New `get_active_patient_id` DI | Validates caregiver relationship before returning dependent UUID |
| `backend/app/services/auth_service.py` | 3 lookups hardened | `MultipleResultsFound`-proof; oldest patient wins |
| `backend/app/services/caregiver_service.py` | `add_dependent` rewrite + OTP fallback | Never share User across self+dependent; phone in `emergency_contact` |
| `backend/app/routers/patients.py` | `/me/*` switched to acting-for DI | 8 endpoints touched |
| `backend/app/routers/appointments.py` | `/mine` + `POST /` switched | Caregiver can book on dependent |
| `backend/app/models/patient.py` | `user_id` nullable | Comment explains why |
| `backend/app/schemas/patient.py` | `PatientProfile.user_id` nullable | Allows dependent serialisation |
| `backend/alembic/versions/0010_patient_user_id_nullable.py` | New migration | Relax NOT NULL + backfill |
| `frontend/lib/api.ts` | Auto-attach `X-Acting-For` | Skips `/caregiver/*` paths |
| `frontend/components/caregiver/ProfileSwitcher.tsx` | `switchToDependent` + cross-cache invalidation | Routes to `/portal` for clean re-mount |
| `frontend/components/patient/shell/PatientShell.tsx` | `ManagingBanner` sub-component | Sticky reminder + exit affordance |
| `frontend/app/(portal)/portal/page.tsx` | Acting-aware patientId + cache key | Dashboard now context-aware |
| `frontend/app/(portal)/portal/vitals/page.tsx` | Cache key includes `acting ?? "self"` | |
| `frontend/app/(portal)/portal/medications/page.tsx` | Same | |
| `frontend/app/(portal)/portal/appointments/page.tsx` | Same | |
| `frontend/app/(portal)/portal/records/page.tsx` | Same | |
| `frontend/app/(portal)/portal/prescriptions/page.tsx` | `acting ?? selfPatientId` | Threaded through to refill mutation too |
| `frontend/app/(portal)/portal/billing/page.tsx` | `acting ?? selfPatientId` | |
| `frontend/app/(portal)/portal/reports/page.tsx` | `acting ?? selfPatientId` | |
| `Architecture.md` | §1 / §3 / §5 / §8 revised; §19.2 expanded; new §19.11 | Aligned with current code |
| `README.md` | Rewritten | Caregiver subsystem, real OTP, OpenAI+Anthropic split, SQLite-dev note |
| `CODE_DOCUMENTATION_REPORT.md` | This file | Replaces prior 2026-05-25 report |

## 6. Assumptions Captured

- The "oldest Patient wins" tiebreak in `auth_service` is safe
  because a User row is always created before its self-Patient
  (auth-service code path) and dependents are always added later
  (caregiver-service code path). Verified by the migration 0010
  backfill — after applying, no `user_id` is shared.
- `X-Acting-For` is a per-request header, not a sticky session
  attribute, so the same JWT can drive both self and dependent
  views simultaneously from two browser tabs. Confirmed manually.
- The header is *omitted* for `/api/caregiver/*` paths so the
  caregiver management endpoints (list/add/revoke dependents) always
  run against the caller's own identity. Documented inline in
  `request()`.
- Cache-key suffix `acting ?? "self"` is sufficient to prevent
  cross-context bleed because Zustand subscribers re-fire on
  `activeDependentId` change, which re-evaluates the cache key.
- Pages embedding `patient_id` in the URL (billing / lab reports /
  prescriptions) intentionally don't use the header — they get
  context-switched by composing the URL from `acting ??
  selfPatientId`. Eventually they should migrate to `/me/...` so the
  whole portal uses one mechanism, but that's a follow-up.

## 7. Security Areas Documented

- **Server-side relationship validation** — `get_active_patient_id`
  loads the relationship via `_load_active_relationship_by_patient`
  which JOINs through `caregiver_profiles.user_id`. A tampered
  `X-Acting-For` value pointing at someone else's dependent yields
  HTTP 403, not data.
- **Header skipped for caregiver-mgmt endpoints** — `/api/caregiver/*`
  must run as the caregiver themselves, never as a dependent.
  Centralised in `request()` / `requestWithMeta()`.
- **JWT remains the source of identity** — `get_active_patient_id`
  still depends on `get_current_patient`, so the header alone
  can't authenticate.
- **No PII in URLs for the new path** — `/api/patients/me/*` carries
  the dependent's id in a header, not the URL, so it doesn't end
  up in browser history / access logs at the URL level. The
  request_id stamped by `AuditMiddleware` captures the audit trail.
- **Defensive read paths** — `auth_service` won't crash even with
  stale duplicate-`user_id` data, so degraded states are
  recoverable without dropping connections.
- **DPDP §6 / §9 / §8(6)** — unchanged from yesterday's work. The
  caregiver OTP consent flow now also works for dependents created
  with `user_id=NULL` (phone read from `emergency_contact`).

## 8. Architecture.md Updated

- [x] §1 Repository layout — added `aria/`, `caregiver/`,
      `health_insights/`, `patient/shell/`, `knowledge_base/`,
      `scripts/`; updated migration count to 0001 → 0010
- [x] §3 Authentication — documented `get_active_patient_id` + the
      `X-Acting-For` header convention
- [x] §5 Frontend conventions — new "Caregiver-context scoping"
      subsection with the `["portal", *, acting ?? "self"]` pattern
- [x] §8 Debugging table — added 3 new symptoms (dependent-shows-
      caregiver-data, empty-on-good-account, OTP-no-phone-on-file)
- [x] §19.2 Schema — added migration 0010 description + root-cause
      narrative for the `MultipleResultsFound` crash and the layered
      fix
- [x] §19.11 (new) — Acting-for wiring with three-layer table
      (store / API client / backend dependency), endpoint coverage
      list, cache-slot pattern, UX affordances, and rationale

## 9. Follow-Up Recommendations

- **Migrate billing / lab-reports / prescriptions to `/me/*` URLs.**
  They currently take `patient_id` in the URL and need explicit
  `acting ?? selfPatientId` handling on the frontend. Moving them
  to `/api/patients/me/billing/...` etc. would let them ride the
  same `X-Acting-For` rail as everything else and remove a class
  of "forgot to swap the id" bugs.
- **Server-side cache-key safety net.** Even with the frontend
  scoping fix in place, a future caller that forgets the cache-
  key suffix could re-introduce the leak. Consider a
  `useScopedPortalQuery(key, fn)` wrapper that bakes in `acting ??
  "self"` so individual pages can't get it wrong.
- **Audit log a context switch.** `caregiver_service.write_audit()`
  currently logs `relationship.created`, `consent.granted`,
  `profile.update`, `relationship.revoked`. Adding `context.entered`
  (with `dependent_patient_id` + `caregiver_user_id` + IP) on every
  `X-Acting-For`-bearing request would give a complete "who looked
  at whose data when" trail for DPDP §8(6).
- **APScheduler — minor-turns-18 + annual re-consent.** Carried over
  from the 2026-05-25 report; still pending.
- **Filter dependents from admin patient search.** Dependents are
  real Patient rows, so they appear in `/api/doctors` search hits.
  Add `WHERE NOT EXISTS (caregiver_relationships ...)` exclusion
  to admin search when undesirable.

## 10. Verification Checklist

- [x] No existing business logic changed (only acting-for additions
      to `/me/*` + auth-service hardening + dependent creation fix)
- [x] No secrets in comments
- [x] Comments explain intent (why-not-what) across every touched file
- [x] All new public symbols documented (Python docstrings, TSDoc on
      `ManagingBanner` + `switchToDependent`)
- [x] `get_active_patient_id` security contract written into both
      docstring and Architecture.md §3
- [x] DPDP §6 / §9 / §8(6) gates still enforced (caregiver consent
      flow unchanged at the contract level — only made compatible
      with `user_id=NULL` dependents)
- [x] LLM streaming + HITL unchanged
- [x] i18n keys touched: none (no new user-facing strings — the
      `ManagingBanner` strings live inside the component for now
      and would be moved to `lib/i18n/*.ts` before localising the
      caregiver UX in a follow-up)
- [x] Architecture.md updated (§1, §3, §5, §8, §19.2, §19.11)
- [x] README.md updated to match real stack + creds + caregiver
      coverage
- [x] Report reflects actual files changed (cross-checked against
      `git status` of working tree)
- [x] Alembic migration applied cleanly:
      `0009_caregiver_tables → 0010_patient_user_id_nullable`
      (verified via `alembic upgrade head`)
- [x] End-to-end backend smoke test (httpx + ASGITransport)
      confirms post-fix behaviour:
      - **Self (Shivani)**: `/me` → Shivani; `/me/vitals` → 11;
        `/me/medications` → 7; `/me/dashboard` → ok;
        `/appointments/mine` → 4; `/prescriptions/patient/<shivani>`
        → 3.
      - **Acting-for (Rashi, fresh dependent)**: `/me` → Rashi;
        `/me/vitals` → 0; `/me/medications` → 0;
        `/me/dashboard` → ok; `/appointments/mine` → 0.
- [x] `npx tsc --noEmit` — only the pre-existing 6 errors in
      `portal/page.tsx` (implicit-any on render helpers) and the
      Hindi-literal-type drift in `lib/i18n/hi.ts` remain. No new
      TypeScript errors introduced by this work.

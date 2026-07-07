# Patient Portal — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/frontend-standards.md`) for detailed PatientGuard configurations, caregiver cache keys, `X-Acting-For` custom headers, and effective patient lookup hooks.

## Local Page Inventory

| Path | File | API | Status |
|---|---|---|---|
| `/portal`                     | `portal/page.tsx`                     | `portalApi.dashboard` | ✅ |
| `/portal/vitals`              | `portal/vitals/page.tsx`              | `portalApi.vitals` | ✅ |
| `/portal/medications`         | `portal/medications/page.tsx`         | `portalApi.medications` | ✅ |
| `/portal/prescriptions`       | `portal/prescriptions/page.tsx`       | `patientPrescriptionsApi.list` | ✅ |
| `/portal/reports`             | `portal/reports/page.tsx`             | `labReportsApi.list` | ✅ |
| `/portal/appointments`        | `portal/appointments/page.tsx`        | `appointmentsApi.list` | ✅ |
| `/portal/appointments/[id]`   | `portal/appointments/[id]/page.tsx`   | `appointmentsApi.tracker` + session SSE | ✅ (M19.9-P2D live tracker) |
| `/portal/appointments/new`    | `portal/appointments/new/page.tsx`    | `appointmentsApi.book` | ✅ |
| `/portal/billing`             | `portal/billing/page.tsx`             | `billingApi.list` | ✅ |
| `/portal/notifications`       | `portal/notifications/page.tsx`       | `notificationsApi.*` | ✅ |
| `/portal/profile`             | `portal/profile/page.tsx`             | `portalApi.updateProfile` | ✅ |
| `/portal/records`             | `portal/records/page.tsx`             | `portalApi.records` | ✅ |
| `/portal/register`            | `portal/register/page.tsx`            | `patientAuthApi.register` | ✅ |
| `/portal/login`               | `portal/login/page.tsx`               | `patientAuthApi.login` | ✅ |
| `/portal/caregiver/dependents`| `portal/caregiver/dependents/page.tsx`| `caregiverApi.listDependents` | ✅ |
| `/portal/caregiver/dependents/add` | `.../add/page.tsx`              | 4-step wizard | ✅ |
| `/portal/caregiver/dependents/[id]`| `.../[id]/page.tsx`             | `caregiverApi.getDependent` | ✅ |
| `/portal/blood`               | `portal/blood/page.tsx`               | `bloodBankApi.myDonorCard` + `myBloodRequests` | ✅ (donor card + request tracking) |

## Local Invariants

1. **Guard Wrap:** Every portal page must call `useRequireAuth()` or sit under `PatientShell` which calls it automatically.
2. **Caregiver context:** cache-key + `X-Acting-For` mechanics live in the auto-loaded rule [`.claude/rules/caregiver-context.md`](../../../.claude/rules/caregiver-context.md) — follow it for every patient-scoped query.
3. **Bespoke Headers:** Use standard components (`PortalEmptyState` and `PortalPageHero`) to preserve design uniformity.
4. **i18n Namespace:** Place strings inside `t.portal.*` namespace in both English and Hindi.

## When to update

Adding a new page → list it in the table above and in [`frontend/ARCHITECTURE.md §9`](../../ARCHITECTURE.md#9-patient-portal--feature-map).

# Patient Portal — Claude Code Context

Loaded when working in `frontend/app/(portal)/**`. Inherits
[`frontend/CLAUDE.md`](../../CLAUDE.md).

What lives here: the patient's authenticated workspace — dashboard,
vitals, medications, prescriptions, lab reports, appointments, billing,
notifications, profile, register, and the caregiver subsystem.

---

## Hard rules

1. **Every page checks `useRequireAuth()`** at the top, or sits under
   `PatientShell` which calls it once for the whole group. Don't
   render data with an unverified token.
2. **Caregiver-aware cache keys are mandatory.** Every `useQuery` whose
   data depends on which patient context is active MUST suffix the key
   with `acting ?? "self"`:
   ```tsx
   const acting = useAppStore((s) => s.activeDependentId);
   useQuery({ queryKey: ["portal", "vitals", acting ?? "self"], queryFn: portalApi.vitals });
   ```
3. **For `patient_id`-in-URL endpoints** (billing / lab reports /
   prescriptions / `RecentLabReportsCard` etc.), read `patientId` as
   `acting ?? selfPatientId`:
   ```tsx
   const selfPatientId = useAppStore((s) => s.patientId);
   const acting        = useAppStore((s) => s.activeDependentId);
   const patientId     = acting ?? selfPatientId;
   ```
4. **`PatientShell` mounts `ManagingBanner`** — don't render your own
   "you're managing X" banner per page.
5. **Use `PortalEmptyState` + `PortalPageHero`** — consistent chrome
   across every portal page. No bespoke headers.
6. **i18n parity.** Strings live in `t.portal.*` namespace in both
   `en.ts` and `hi.ts`.

---

## Page inventory

| Path | File | API | Status |
|---|---|---|---|
| `/portal`                     | `portal/page.tsx`                     | `portalApi.dashboard` + cards take patientId | ✅ |
| `/portal/vitals`              | `portal/vitals/page.tsx`              | `portalApi.vitals` | ✅ |
| `/portal/medications`         | `portal/medications/page.tsx`         | `portalApi.medications` | ✅ |
| `/portal/prescriptions`       | `portal/prescriptions/page.tsx`       | `patientPrescriptionsApi.list/.detail/.requestRefill` | ✅ |
| `/portal/reports`             | `portal/reports/page.tsx`             | `labReportsApi.list/.detail/.trending` | ✅ |
| `/portal/appointments`        | `portal/appointments/page.tsx`        | `appointmentsApi.list/.cancel` | ✅ |
| `/portal/appointments/new`    | `portal/appointments/new/page.tsx`    | `appointmentsApi.book` + slot APIs | ✅ |
| `/portal/billing`             | `portal/billing/page.tsx`             | `billingApi.list/.summary/.detail` | ✅ |
| `/portal/notifications`       | `portal/notifications/page.tsx`       | `notificationsApi.*` | ✅ |
| `/portal/profile`             | `portal/profile/page.tsx`             | `portalApi.updateProfile` (consent flips) | ✅ |
| `/portal/records`             | `portal/records/page.tsx`             | `portalApi.records` | ✅ |
| `/portal/register`            | `portal/register/page.tsx`            | `patientAuthApi.register` (address + 3 consents) | ✅ |
| `/portal/login`               | `portal/login/page.tsx`               | `patientAuthApi.login` + `authApi.verifyOtp` | ✅ |
| `/portal/caregiver/dependents`| `portal/caregiver/dependents/page.tsx`| `caregiverApi.listDependents` | ✅ |
| `/portal/caregiver/dependents/add` | `.../add/page.tsx`              | 4-step wizard | ✅ |
| `/portal/caregiver/dependents/[id]`| `.../[id]/page.tsx`             | `caregiverApi.getDependent/.updateDependent` | ✅ |

---

## Caregiver subsystem inside the portal

The caregiver flow shares the same shell as the rest of the portal,
but adds:

- **`ProfileSwitcher`** in `PatientHeader` — dropdown for self + each
  active dependent + "Add dependent" + "Manage all". Auto-hides into
  a discreet chip when the user has no dependents.
- **`ManagingBanner`** in `PatientShell` — sticky amber strip rendered
  only when `activeDependentId` is set. Includes "Back to my profile"
  button that invalidates every portal cache slot.
- **`X-Acting-For` header** auto-attached by `lib/api.ts:request()` on
  every non-`/caregiver/*` request. Backend resolves via
  `get_active_patient_id`.

Switching context routes through `ProfileSwitcher.switchToDependent()`
which:
1. Calls `setActiveDependent({id, name})` on Zustand.
2. Invalidates `["portal"]`, `["billing"]`, `["lab-reports"]`,
   `["prescriptions"]`, `["notifications"]`, `["appointments"]`.
3. Routes to `/portal` for a clean re-mount.

---

## Anti-patterns

- ❌ `useState` for any data from `/api/*` — use React Query.
- ❌ Cache key without `acting ?? "self"` suffix on a portal query.
- ❌ Using `useAppStore((s) => s.patientId)` directly when the page
  takes `patient_id` in the URL — that ignores caregiver context.
  Use `acting ?? selfPatientId`.
- ❌ Importing from `(doctor)` or `(admin)` — those portals are
  separate. Cross-portal sharing goes through `components/ui/` or
  `components/layout/`.
- ❌ Bespoke skeletons / empty states — use `PortalEmptyState` and
  `<Skeleton>` from `components/ui/`.
- ❌ Reading `localStorage` directly for caregiver state — go through
  `useAppStore`.

---

## Common patterns

### Skeleton while loading
```tsx
{isLoading ? <Skeleton className="h-24 rounded-xl" /> : <Card>…</Card>}
```

### Empty state with CTA
```tsx
<PortalEmptyState
  icon={Pill}
  title={t.portal.empty.prescriptionsTitle}
  description={t.portal.empty.prescriptionsDesc}
  action={{ label: t.portal.bookAppointment, href: "/portal/appointments/new", icon: Calendar }}
/>
```

### Hero with live indicator + actions
```tsx
<PortalPageHero
  title={t.appointments.title}
  subtitle={t.portal.appointmentsSubtitle}
  live                                  /* pulsing dot */
  actions={<BookAppointmentButton />}
/>
```

### Polling
React Query `refetchInterval: 60_000` on dashboard / appointments /
notifications. 30 s on the notification badge specifically.

---

## When to update

Adding a new page → list it in the table above and in
[`frontend/ARCHITECTURE.md §9`](../../ARCHITECTURE.md#9-patient-portal--feature-map).
Adding a new caregiver flow → also update root
`Architecture.md §19` if it touches the caregiver contract surface.

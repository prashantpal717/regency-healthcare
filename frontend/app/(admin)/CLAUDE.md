# Admin / Staff Portals — Claude Code Context

Loaded when working in `frontend/app/(admin)/**`. Inherits
[`frontend/CLAUDE.md`](../../CLAUDE.md).

What lives here: every non-patient, non-doctor staff portal —
operations dashboard, pharmacy, nurse, admin grievance queue,
staff portal hub, staff profile.

---

## Hard rules

1. **Every page wraps in `<AdminGuard allow={[...]}>`** with the
   exact roles permitted. The guard handles role check, redirect to
   `/staff-login?portal=...`, and the unauthorised state.
2. **`PortalLogoBar` is the only chrome.** The `(admin)/layout.tsx`
   renders a single sticky bar (Regency logo + LanguageToggle + user-menu
   dropdown). **Never add a `<PortalHeader>` (or any duplicate back-link /
   chip / sign-out button) inside a page** — that component was retired
   in M16. Pages start straight at the eyebrow + title block.
3. **No public Navbar.** Don't import `(public)` layout pieces.
4. **Backend coverage isn't guaranteed.** Some portals run on MSW
   today (nurse). Check the status table below before assuming
   `/api/<portal>/*` exists.
5. **i18n parity.** Strings live in `t.<portal>.*` (`t.operations.*`,
   `t.pharmacy.*`, `t.pharmacyMvp.*`, `t.staffPortal.*`, `t.nurse.*`, etc.) in both `en.ts` and `hi.ts`.
6. **Polling cadence depends on the surface.** Defaults:
   - Operations dashboard, audit viewer, legacy refill queue: **30 s**
   - Pharmacy MVP lane queue + patient tracking: **5 s**
   - Pharmacy counter-display (TV): **3 s** (`refetchIntervalInBackground: true`)
   - Pharmacy inventory dashboard: **60 s**
   Pick the right one — the queue feels broken at 30 s and the counter-display burns bandwidth at 5 s.

---

## Portal inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/operations`                | `operations/page.tsx`                | `admin`              | `routers/operations.py` | ✅ Live |
| `/pharmacy`                  | `pharmacy/page.tsx`                  | `pharmacist, admin`  | `routers/pharmacy.py`   | ✅ Live — 4 tabs: Live Queue (default) / Inventory / Refills (legacy) / Legacy Queue |
| `/pharmacy/dispense/[id]`    | `pharmacy/dispense/[id]/page.tsx`    | `pharmacist, admin`  | `routers/pharmacy.py`   | ✅ Live — 3-panel guided dispense |
| `/pharmacy/counter-display`  | `pharmacy/counter-display/page.tsx`  | **none (public)**    | `routers/pharmacy.py`   | ✅ Live — TV display, 3-s polling |
| `/pharmacy/audit`            | `pharmacy/audit/page.tsx`            | `admin, pharmacist`  | `routers/pharmacy.py`   | ✅ Live — paginated audit-log viewer |
| `/nurse`                     | `nurse/page.tsx`                     | `nurse`              | **MSW only**            | 🟡 Backend pending |
| `/admin/grievances`          | `admin/grievances/page.tsx`          | `admin`              | `routers/grievance.py`  | ✅ Live |
| `/staff-portal`              | `staff-portal/page.tsx`              | any staff            | (UI hub — no backend)   | ✅ Live |
| `/staff/profile`             | `staff/profile/page.tsx`             | any staff            | `routers/auth.py` (`POST /auth/staff/change-password`) | ✅ Live — read-only identity + password rotation. Linked from the user-menu dropdown in `PortalLogoBar`. |

### Pharmacy MVP — quick anatomy

- Cache keys are namespaced `["pharmacy-mvp", ...]` to coexist with legacy `["pharmacy-queue"]`.
- Money comes from the backend as **integer paise** — render with `paise / 100` + 2-decimal locale formatting. Don't `Number.toFixed(2)` on raw paise.
- WebAudio emergency beep lives in `LaneQueueBoard.playEmergencyBeep()`, gated by `prefers-reduced-motion`. Track played IDs in `useRef<Set<string>>` to avoid repeats during polling.
- The `/pharmacy/counter-display` page **must not** wrap in `<AdminGuard>` — it's designed for an unattended TV. Drop a footer note if you ever tighten this.

---

## `<AdminGuard>` usage

```tsx
import { AdminGuard } from "@/components/guards/AdminGuard";

export default function OperationsPage() {
  return (
    <AdminGuard allow={["admin"]}>
      <OperationsDashboard />
    </AdminGuard>
  );
}
```

Roles available in the typed `StaffRole` (`lib/store.ts`): `admin`,
`doctor`, `pharmacist`, `nurse`. Backend additionally seeds
`senior_pharmacist` + `inventory_manager` — to use them in `allow={[…]}`
you must extend `StaffRole` first. `allow` takes a list — multi-role
pages (e.g. `/staff/profile`, `/pharmacy/audit`) list every role permitted.

Redirect target: `/staff-login?portal=<inferred>&next=<currentPath>`.
The login page reads `?portal=` to render the right role's branding +
calls `inferPortalFromNext()` to decide which portal to bounce back to.

---

## Conventions

### Polling
```tsx
useQuery({
  queryKey: ["operations", "metrics"],
  queryFn: operationsApi.metrics,
  refetchInterval: 30_000,
  refetchOnWindowFocus: true,
});
```

### Tab navigation inside a page
Use the `[tab, setTab]` pattern from the nurse portal — three pills
backed by `useState<TabKey>(...)`. Don't switch routes for tabs unless
the URL state genuinely needs to be shareable.

### Tables for staff dashboards
Use `<table>` with Tailwind classes for staff dashboards — they expect
dense data layouts. Use `<Card>` grids only for entry-point hubs.

### Status badges
```tsx
<Badge variant={ status === "ready" ? "success" :
                 status === "pending" ? "warning" :
                 "default" }>{status}</Badge>
```
Available variants: `default`, `secondary`, `destructive`, `success`,
`warning`, `outline`.

---

## Nurse portal special case (MSW-only)

Until the backend nurse router lands, `nurseApi` calls hit MSW handlers
in `mocks/handlers/nurse.ts` returning 8 mock patients across 3 wards
+ 8 tasks at mixed priorities. The UI is production-ready — only the
backend swap remains.

When the backend lands:
1. Add `backend/app/routers/nurse.py` + `services/nurse_service.py`.
2. Apply `/api/nurse/dashboard`, `/admissions/{id}/vitals`,
   `/tasks/{id}` to match the existing MSW contract.
3. Remove the nurse MSW handlers (or keep them gated by
   `NEXT_PUBLIC_USE_MSW=true` for offline demos).

---

## Adding a planned portal (employee / lab / inventory / front-desk / super-admin)

Run `/new-portal <name>`. The command:

1. Creates `app/(admin)/<name>/page.tsx` with `<AdminGuard allow={[name]}>`.
2. Adds `t.<name>.*` namespace to `en.ts` + `hi.ts`.
3. Adds a card to `staff-portal/page.tsx`.
4. Adds a `PORTAL_ROLES.<name>` entry in `staff-login/page.tsx`.
5. Extends `StaffRole` in `lib/store.ts`.
6. Stubs `mocks/handlers/<name>.ts` so the page renders without backend.
7. Drops a scoped `CLAUDE.md` in the new folder with portal-specific
   conventions.

---

## Anti-patterns

- ❌ Pages without an `<AdminGuard>` wrapper.
- ❌ Importing `PortalHeader` — retired in M16. Every admin page now starts straight at its eyebrow/title block; identity + sign-out + Edit Profile + language toggle all live in `PortalLogoBar` at the layout level. The file is still in the repo for git-history sake but should not be referenced from new code.
- ❌ Reading patient data in a staff portal — staff fetches happen via
  `/api/doctor/patients/{id}`, `/api/pharmacy/queue`, etc. Never reuse
  the patient-portal `portalApi` here.
- ❌ Importing from `(portal)` route group — patient code is separate.
- ❌ Hard-coded ward / facility names — use the facilities API and
  pass the id around.
- ❌ Mixing tab state with router state — pick one (we use `useState`
  for non-shareable tabs).

---

## When to update

Adding a new admin page → table above + 
[`frontend/ARCHITECTURE.md §11`](../../ARCHITECTURE.md#11-admin--staff-portals--page-map).
Adding a whole new portal → also update root `CLAUDE.md` "Active portal
inventory" + `CODE_DOCUMENTATION_REPORT.md §1 features delivered`.

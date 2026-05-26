# Admin / Staff Portals — Claude Code Context

Loaded when working in `frontend/app/(admin)/**`. Inherits
[`frontend/CLAUDE.md`](../../CLAUDE.md).

What lives here: every non-patient, non-doctor staff portal —
operations dashboard, pharmacy, nurse, admin grievance queue, copilot
playground, staff portal hub.

---

## Hard rules

1. **Every page wraps in `<AdminGuard allow={[...]}>`** with the
   exact roles permitted. The guard handles role check, redirect to
   `/staff-login?portal=...`, and the unauthorised state.
2. **No public Navbar.** The `(admin)/layout.tsx` brings its own
   chrome — don't import `(public)` layout pieces.
3. **Backend coverage isn't guaranteed.** Some portals run on MSW
   today (nurse). Check the status table below before assuming
   `/api/<portal>/*` exists.
4. **i18n parity.** Strings live in `t.<portal>.*` (`t.operations.*`,
   `t.pharmacy.*`, `t.nurse.*`, etc.) in both `en.ts` and `hi.ts`.
5. **30-second polling** is the convention for live-feel dashboards
   (operations, pharmacy queue, nurse tasks). Use React Query
   `refetchInterval: 30_000`.

---

## Portal inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/operations`        | `operations/page.tsx`        | `admin`            | `routers/operations.py`    | ✅ Live |
| `/pharmacy`          | `pharmacy/page.tsx`          | `pharmacist`       | `routers/pharmacy.py`      | ✅ Live |
| `/nurse`             | `nurse/page.tsx`             | `nurse`            | **MSW only**               | 🟡 Backend pending |
| `/admin/grievances`  | `admin/grievances/page.tsx`  | `admin`            | `routers/grievance.py`     | ✅ Live |
| `/copilot`           | `copilot/page.tsx`           | `doctor`, `admin`  | `routers/copilot.py`       | ✅ Live |
| `/staff-portal`      | `staff-portal/page.tsx`      | any staff          | (UI hub — no backend)      | ✅ Live |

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

Roles available: `admin`, `doctor`, `pharmacist`, `nurse`. `allow`
takes a list — multi-role pages (e.g. copilot) list every role
permitted.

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

# Admin / Staff Portals — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/frontend-standards.md`) for detailed AdminGuard routing details, Zustand stores, MSW handler patterns, and React Query structures.

## Local Inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/operations`                | `operations/page.tsx`                | `admin`              | `routers/operations.py` | ✅ Live |
| `/pharmacy`                  | `pharmacy/page.tsx`                  | `pharmacist, admin`  | `routers/pharmacy.py`   | ✅ Live |
| `/pharmacy/dispense/[id]`    | `pharmacy/dispense/[id]/page.tsx`    | `pharmacist, admin`  | `routers/pharmacy.py`   | ✅ Live |
| `/pharmacy/counter-display`  | `pharmacy/counter-display/page.tsx`  | **none (public)**    | `routers/pharmacy.py`   | ✅ Live |
| `/pharmacy/audit`            | `pharmacy/audit/page.tsx`            | `admin, pharmacist`  | `routers/pharmacy.py`   | ✅ Live |
| `/nurse`                     | `nurse/page.tsx`                     | `nurse`              | `routers/nurse_portal.py` + `routers/ipd_admissions.py` | ✅ Live (IPD P0–P4: ward board · vitals · meds/MAR · tasks · SBAR handover · care-plan/I-O/escalation) |
| `/admin/grievances`          | `admin/grievances/page.tsx`          | `admin`              | `routers/grievance.py`  | ✅ Live |
| `/billing`                   | `billing/page.tsx`                   | `admin, finance`     | `routers/billing_config.py` | ✅ Live (E2) |
| `/billing/dashboard`         | `billing/dashboard/page.tsx`         | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/accounts`          | `billing/accounts/page.tsx`          | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/accounts/[id]`     | `billing/accounts/[id]/page.tsx`     | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/day-close`         | `billing/day-close/page.tsx`         | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/claims`            | `billing/claims/page.tsx`            | `admin, finance, billing_exec, cashier` | `routers/billing_claims.py` | ✅ Live (E6) |
| `/billing/claims/[id]`       | `billing/claims/[id]/page.tsx`       | `admin, finance, billing_exec, cashier` | `routers/billing_claims.py` | ✅ Live (E6) |
| `/staff-portal`              | `staff-portal/page.tsx`              | any staff            | (UI hub — no backend)   | ✅ Live |

## Local Invariants

1. **Guard Wrap:** All pages must wrap inside `<AdminGuard allow={[...]}>` with appropriate roles.
2. **Logo Bar:** `PortalLogoBar` is the layout chrome. Never render a duplicate navigation header or Sign Out button.
3. **i18n Namespace:** Place strings inside `t.<portal>.*` namespace in both English and Hindi.
4. **Polling Intervals:** Lane queue/patient track = 5s; TV counter-display = 3s; operations/audit = 30s.

## When to update

Adding a new admin page → table above + [`frontend/ARCHITECTURE.md §11`](../../ARCHITECTURE.md#11-admin--staff-portals--page-map).
Adding a whole new portal → update `docs/portals.md` + `docs/features_delivered.md` (when requested).

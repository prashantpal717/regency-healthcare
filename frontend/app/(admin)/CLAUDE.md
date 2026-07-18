# Admin / Staff Portals — Claude Code Context

<!-- Slimmed 2026-07-07 (ADR 0008): HR rows moved to hr/CLAUDE.md, inventory
     rows live only in inventory/CLAUDE.md; added the previously-missing
     analytics + IPD pages. Keep this file to the shared (admin) surface. -->

Refer to the `document-fullstack-codebase` skill
(`references/frontend-standards.md`) for AdminGuard routing details, Zustand
stores, MSW handler patterns, and React Query structures.

**Sub-portals with their own scoped context (loads when you work there):**
[`hr/CLAUDE.md`](./hr/CLAUDE.md) (HR & Workforce ERP) ·
[`inventory/CLAUDE.md`](./inventory/CLAUDE.md) (general supply chain).

## Local Inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/operations`                | `operations/page.tsx`                | `admin`              | `routers/operations.py` (`GET /api/operations/dashboard` combined payload) | ✅ Live (Jul 2026 command-centre redesign) |
| `/operations/alerts`         | `operations/alerts/page.tsx`         | `admin`              | ″ (lifecycle mutations MSW-only for MVP demo) | ✅ Live |
| `/operations/flow`           | `operations/flow/page.tsx`           | `admin`              | ″ (extended panels optional in payload) | ✅ Live |
| `/pharmacy`                  | `pharmacy/page.tsx`                  | `pharmacist, admin`  | `routers/pharmacy.py`   | ✅ Live |
| `/pharmacy/dispense/[id]`    | `pharmacy/dispense/[id]/page.tsx`    | `pharmacist, admin`  | `routers/pharmacy.py`   | ✅ Live |
| `/pharmacy/counter-display`  | `pharmacy/counter-display/page.tsx`  | **none (public)**    | `routers/pharmacy.py`   | ✅ Live |
| `/pharmacy/audit`            | `pharmacy/audit/page.tsx`            | `admin, pharmacist`  | `routers/pharmacy.py`   | ✅ Live |
| `/nurse`                     | `nurse/page.tsx`                     | `nurse`              | `routers/nurse_portal.py` + `routers/ipd_admissions.py` | ✅ Live (IPD P0–P4: ward board · vitals · MAR · tasks · SBAR · care-plan/I-O/escalation) |
| `/admin/grievances`          | `admin/grievances/page.tsx`          | `admin`              | `routers/grievance.py`  | ✅ Live |
| `/admin/feedback`            | `admin/feedback/page.tsx`            | `admin`              | `feedbackApi`/`feedbackGraphApi`/`feedback360Api` → `/api/feedback/admin/*` (`routers/feedback.py`) | ✅ Live (feedback P0–P4 builder: questions · templates · triggers · invitations · service graph · pulse/scorecards · 360) |
| `/billing`                   | `billing/page.tsx`                   | `admin, finance`     | `routers/billing_config.py` | ✅ Live (E2) |
| `/billing/dashboard`         | `billing/dashboard/page.tsx`         | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/accounts`          | `billing/accounts/page.tsx`          | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/accounts/[id]`     | `billing/accounts/[id]/page.tsx`     | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/day-close`         | `billing/day-close/page.tsx`         | `admin, finance, billing_exec, cashier` | `routers/billing_portal.py` | ✅ Live (E4) |
| `/billing/claims`            | `billing/claims/page.tsx`            | `admin, finance, billing_exec, cashier` | `routers/billing_claims.py` | ✅ Live (E6) |
| `/billing/claims/[id]`       | `billing/claims/[id]/page.tsx`       | `admin, finance, billing_exec, cashier` | `routers/billing_claims.py` | ✅ Live (E6) |
| `/analytics`                 | `analytics/page.tsx`                 | `leadership_analytics, admin` | `analyticsApi` → `routers/analytics.py` | ✅ Live (AI analytics dashboard) |
| `/analytics/experience`      | `analytics/experience/page.tsx`      | `leadership_analytics, admin` | `feedbackXmApi` → `/api/feedback/xm/*` (`routers/feedback.py`) | ✅ Live (feedback Phase 5 — XM command centre) |
| `/ipd`                       | `ipd/page.tsx`                       | `ipd_coordinator, admin, front_desk, nurse` | `ipdPortalApi` → `/api/ipd/*` (`routers/ipd_admissions.py`) | ✅ Live |
| `/ipd/admissions`            | `ipd/admissions/page.tsx`            | ″                    | ″ | ✅ Live |
| `/ipd/beds`                  | `ipd/beds/page.tsx`                  | ″                    | ″ | ✅ Live |
| `/ipd/transfers`             | `ipd/transfers/page.tsx`             | ″                    | ″ | ✅ Live |
| `/ipd/discharges`            | `ipd/discharges/page.tsx`            | ″                    | ″ | ✅ Live |
| `/ipd/housekeeping`          | `ipd/housekeeping/page.tsx`          | `housekeeping, ipd_coordinator, admin` | ″ | ✅ Live |
| `/ipd/ot`                    | `ipd/ot/page.tsx`                    | `ipd_coordinator, admin, doctor, nurse, front_desk` | `otApi` → `routers/ot.py` (+ `ipdPortalApi`, `doctorsApi`) | ✅ Live (Phase 3 OT slate) |
| `/ipd/reports`               | `ipd/reports/page.tsx`               | `ipd_coordinator, admin` | `routers/ipd_admissions.py` | ✅ Live |
| `/hr/**` (20 pages)          | see [`hr/CLAUDE.md`](./hr/CLAUDE.md) | `hr_manager` / `payroll_admin` / `finance` / `admin` | `routers/{hr,payroll,credentialing,…}.py` | ✅ Live |
| `/inventory/**` (16 pages)   | see [`inventory/CLAUDE.md`](./inventory/CLAUDE.md) | inventory roles + `admin` | `routers/inventory_portal.py` | ✅ Live (P1–P6) |
| `/staff-portal`              | `staff-portal/page.tsx`              | any staff            | (UI hub — no backend)   | ✅ Live |

## Local Invariants

1. **Guard Wrap:** All pages must wrap inside `<AdminGuard allow={[...]}>` with appropriate roles.
2. **Shell chrome:** `(admin)/layout.tsx` resolves the active sub-portal from the pathname and renders the unified `StaffShell` (sidebar + topbar driven by `lib/staff/registry.ts`; `/staff-portal` + `/staff/profile` get topbar-only hub chrome; `/pharmacy/counter-display` renders bare). Never render a duplicate navigation header or Sign Out button — nav changes go in the registry, not in pages.
3. **i18n Namespace:** Place strings inside `t.<portal>.*` namespace in both English and Hindi (IPD uses `t.ipd.*`; HR modules each have their own — see `hr/CLAUDE.md`).
4. **Polling Intervals:** Lane queue/patient track = 5s; TV counter-display = 3s; operations/audit = 30s.

## When to update

Adding a new admin page → table above + [`frontend/ARCHITECTURE.md §11`](../../ARCHITECTURE.md#11-admin--staff-portals--page-map).
Adding a whole new portal → update `docs/portals.md` + `docs/features_delivered.md` (when requested).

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
| `/hr/credentialing`          | `hr/credentialing/page.tsx`          | `hr_manager, admin`  | `routers/credentialing.py` | ✅ Live (HR P3.S1 moat — credentialing/privileging HITL) |
| `/hr/rostering`              | `hr/rostering/page.tsx`              | `hr_manager, admin`  | `routers/rostering.py`  | ✅ Live (HR P3.S2 — skill-mix safety board) |
| `/hr/duty`                   | `hr/duty/page.tsx`                   | `hr_manager, admin`  | `routers/duty.py`       | ✅ Live (HR P3.S3 — on-call rota + CME tracker) |
| `/hr/locum`                  | `hr/locum/page.tsx`                  | `hr_manager, admin`  | `routers/locum.py`      | ✅ Live (HR P3.S4 — locum engagements + per-session pay) |
| `/hr/nabh`                   | `hr/nabh/page.tsx`                   | `hr_manager, admin`  | `routers/nabh.py`       | ✅ Live (HR A3 — NABH HRM evidence pack: facility readiness + per-employee compliance dossier) |
| `/hr/recruitment`            | `hr/recruitment/page.tsx`            | `hr_manager, admin`  | `routers/recruitment.py`| ✅ Live (HR — Recruitment/ATS: requisitions + candidate pipeline + **AI resume parsing, HITL-gated**) |
| `/hr/copilot`                | `hr/copilot/page.tsx`                | `hr_manager, admin`  | `routers/hr_copilot.py` | ✅ Live (HR — **HR Copilot**: advisory, read-only AI chat grounded in a live workforce snapshot) |
| `/hr/payroll/anomalies`      | `hr/payroll/anomalies/page.tsx`      | `payroll_admin, finance, admin` | `routers/payroll.py` (anomaly endpoints) | ✅ Live (HR — **Payroll anomaly detection**: statistical + LLM scan, **HITL** acknowledge/dismiss) |
| `/hr/performance`            | `hr/performance/page.tsx`            | `hr_manager, admin`  | `routers/performance.py` | ✅ Live (HR Phase 2 — **Performance/PMS**: cycles + appraisals + manager review w/ **AI-summary HITL**; feeds NABH A3) |
| `/hr/training`               | `hr/training/page.tsx`               | `hr_manager, admin`  | `routers/training.py` | ✅ Live (HR Phase 2 — **Training/L&D**: catalogue + sessions + roster/completion; feeds NABH A3 `HRM.TRAINING`) |
| `/hr/onboarding`             | `hr/onboarding/page.tsx`             | `hr_manager, admin`  | `routers/onboarding.py` | ✅ Live (HR Phase 2 — **Onboarding**: pre-join checklist + doc verification gate; completion converts case → Employee) |
| `/hr/reimbursements`         | `hr/reimbursements/page.tsx`         | `hr_manager, payroll_admin, finance, admin` | `routers/reimbursement.py` | ✅ Live (HR Phase 2 — **Reimbursements** review: approve/reduce/reject/pay; money in paise) |
| `/hr/loans`                  | `hr/loans/page.tsx`                  | `hr_manager, payroll_admin, finance, admin` | `routers/loan.py` | ✅ Live (HR Phase 2 — **Loans**: approve (rate/tenure→EMI), disburse→schedule, mark EMIs paid; money in paise) |
| `/hr/exits`                  | `hr/exits/page.tsx`                  | `hr_manager, payroll_admin, finance, admin` | `routers/exit_.py` | ✅ Live (HR Phase 2 capstone — **Exit + auto-FnF**: clearance + FnF auto-pulling loans/reimbursements → marks employee exited) |
| `/hr/attrition`              | `hr/attrition/page.tsx`              | `hr_manager, admin`  | `routers/attrition.py` | ✅ Live (HR Phase 2 — **Attrition prediction**: heuristic flight-risk scan + AI briefing + **AI retention action HITL** acknowledge/dismiss) |
| `/inventory`                 | `inventory/page.tsx`                 | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P1 — KPI dashboard + at-risk zone) |
| `/inventory/items`           | `inventory/items/page.tsx`           | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P1 — item master + create) |
| `/inventory/vendors`         | `inventory/vendors/page.tsx`         | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P2 — vendor master) |
| `/inventory/receive`         | `inventory/receive/page.tsx`         | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P2 — goods receipt / GRN) |
| `/inventory/indents`         | `inventory/indents/page.tsx`         | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P3 — indents / FEFO transfers) |
| `/inventory/counts`          | `inventory/counts/page.tsx` + `[id]` | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P3 — cycle counting) |
| `/inventory/requisitions`    | `inventory/requisitions/page.tsx`    | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P4 — requisitions) |
| `/inventory/purchase-orders` | `inventory/purchase-orders/page.tsx` | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P4 — purchase orders) |
| `/inventory/returns`         | `inventory/returns/page.tsx`         | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P4 — vendor returns) |
| `/inventory/expiry`          | `inventory/expiry/page.tsx`          | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P5 — tiered expiry report) |
| `/inventory/recalls`         | `inventory/recalls/page.tsx`         | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P5 — recall + batch trace) |
| `/inventory/cold-chain`      | `inventory/cold-chain/page.tsx`      | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P5 — cold-chain register) |
| `/inventory/controlled`      | `inventory/controlled/page.tsx`      | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P5 — controlled register) |
| `/inventory/analytics`       | `inventory/analytics/page.tsx`       | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P6 — analytics + CSV exports) |
| `/inventory/forecasts`       | `inventory/forecasts/page.tsx`       | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Inventory P6 — AI demand forecast, HITL) |
| `/staff-portal`              | `staff-portal/page.tsx`              | any staff            | (UI hub — no backend)   | ✅ Live |

## Local Invariants

1. **Guard Wrap:** All pages must wrap inside `<AdminGuard allow={[...]}>` with appropriate roles.
2. **Shell chrome:** `(admin)/layout.tsx` resolves the active sub-portal from the pathname and renders the unified `StaffShell` (sidebar + topbar driven by `lib/staff/registry.ts`; `/staff-portal` + `/staff/profile` get topbar-only hub chrome; `/pharmacy/counter-display` renders bare). Never render a duplicate navigation header or Sign Out button — nav changes go in the registry, not in pages.
3. **i18n Namespace:** Place strings inside `t.<portal>.*` namespace in both English and Hindi.
4. **Polling Intervals:** Lane queue/patient track = 5s; TV counter-display = 3s; operations/audit = 30s.

## When to update

Adding a new admin page → table above + [`frontend/ARCHITECTURE.md §11`](../../ARCHITECTURE.md#11-admin--staff-portals--page-map).
Adding a whole new portal → update `docs/portals.md` + `docs/features_delivered.md` (when requested).

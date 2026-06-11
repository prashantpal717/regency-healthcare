# Blood Bank Portal — Claude Code Context

The `(blood-bank)` route group — the staff-facing Blood Bank portal (Phase 1:
donor registry + inventory). Backend: `routers/blood_bank.py` (services
`blood_donor_service` + `blood_inventory_service`). Accent: **red/rose**.

## Local Inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/blood-bank`                          | `blood-bank/page.tsx`                          | `admin` + blood-bank roles | `GET /api/blood-bank/metrics` | ✅ Live (dashboard: KPIs + stock grid) |
| `/blood-bank/donors`                   | `blood-bank/donors/page.tsx`                   | ″ | `/api/blood-bank/donors` | ✅ Live (registry + register form) |
| `/blood-bank/donors/[donorId]`         | `blood-bank/donors/[donorId]/page.tsx`         | ″ | `/api/blood-bank/donors/{id}` | ✅ Live (profile, eligibility, defer) |
| `/blood-bank/donations`                | `blood-bank/donations/page.tsx`                | ″ | `/api/blood-bank/donations` | ✅ Live (worklist + record) |
| `/blood-bank/donations/[donationId]`   | `blood-bank/donations/[donationId]/page.tsx`   | ″ | `/api/blood-bank/donations/{id}` | ✅ Live (separate + screening entry) |
| `/blood-bank/screening`                | `blood-bank/screening/page.tsx`                | ″ | `/api/blood-bank/donations?screening_status=entered` | ✅ Live (officer HITL review) |
| `/blood-bank/inventory`                | `blood-bank/inventory/page.tsx`                | ″ | `/api/blood-bank/units` | ✅ Live (FEFO list + discard) |

## Local Invariants

1. **Guard Wrap:** The shell (`blood-bank/layout.tsx`) wraps everything in
   `<AdminGuard allow={["admin", "blood_bank_technician", "blood_bank_officer"]}
   portal="blood-bank">`. The backend accepts the calls (`get_optional_user`)
   and attributes audit rows when a token is present.
2. **i18n Namespace:** All strings live under `t.bloodBank.*` in both `en.ts`
   and `hi.ts` (key structures must stay identical).
3. **HITL gate:** Units are **never** auto-released. A donation's components
   sit in `quarantine` until an officer accepts the screening on
   `/blood-bank/screening`. A reactive TTI marker disables Accept — it can only
   be rejected (mirrors the lab pathologist sign-out gate).
4. **Polling:** Dashboard, donations worklist, and screening queue poll at 5 s;
   inventory at 15 s (admin-portal live-queue convention).
5. **API:** All calls go through `bloodBankApi` in `lib/api.ts`; badge variants
   via `lib/blood-bank/bloodBankStatus.ts`.
6. **Roles:** `blood_bank_technician` enters results; `blood_bank_officer`
   releases/discards. RBAC is enforced by the shell guard (Phase 1); a stricter
   backend officer-gate is reserved for Phase 2 (the clinical transfusion loop).

## When to update

Adding a new blood-bank page → table above. Whole-portal status →
`docs/portals.md` + `docs/features_delivered.md` (when requested). Phase 2
(requisition → crossmatch → issue → transfusion) lands new pages here.

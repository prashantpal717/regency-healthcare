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
| `/blood-bank/requests`                 | `blood-bank/requests/page.tsx`                 | ″ | `/api/blood-bank/requests` | ✅ Live (P2: worklist + raise request) |
| `/blood-bank/requests/[requestId]`     | `blood-bank/requests/[requestId]/page.tsx`     | ″ | `/api/blood-bank/requests/{id}` | ✅ Live (P2: reserve → crossmatch → issue → transfusion) |
| `/blood-bank/camps`                    | `blood-bank/camps/page.tsx`                    | ″ | `/api/blood-bank/camps` | ✅ Live (P3b: drives + collection-vs-target) |
| `/blood-bank/inventory`                | `blood-bank/inventory/page.tsx`                | ″ | `/api/blood-bank/units` | ✅ Live (FEFO list + discard) |
| `/blood-bank/analytics`                | `blood-bank/analytics/page.tsx`                | ″ | `/api/blood-bank/{analytics,alerts,export}` | ✅ Live (P3: analytics, alerts, CSV exports) |

## Local Invariants

1. **Guard Wrap:** The shell (`blood-bank/layout.tsx`) wraps everything in
   `<AdminGuard allow={["admin", "blood_bank_technician", "blood_bank_officer"]}
   portal="blood-bank">`. The backend accepts the calls (`get_optional_user`)
   and attributes audit rows when a token is present.
2. **i18n Namespace:** All strings live under `t.bloodBank.*` in both `en.ts`
   and `hi.ts` (key structures must stay identical).
3. **HITL gates:** Units are **never** auto-released. (a) Screening: a
   donation's components sit in `quarantine` until an officer accepts the
   screening on `/blood-bank/screening`; a reactive TTI marker disables Accept.
   (b) Crossmatch (Phase 2): a reserved unit is only issuable after an officer
   accepts a **compatible** crossmatch on the request workspace; an incompatible
   crossmatch disables Accept. Both mirror the lab pathologist sign-out gate.
4. **Compatibility:** Reservation only picks ABO/Rh-compatible stock
   (`blood_request_service.is_compatible` — red-cell vs plasma vs platelet
   rules); the human crossmatch is the final safety gate before issue.
5. **Polling:** Dashboard, donations worklist, screening queue, requests
   worklist, and request workspace poll at 5 s; inventory at 15 s.
6. **API:** All calls go through `bloodBankApi` in `lib/api.ts`; badge variants
   via `lib/blood-bank/bloodBankStatus.ts`. The request workspace reuses
   `frontDeskApi.searchPatients` for the recipient picker.
7. **Roles:** `blood_bank_technician` enters results/crossmatches;
   `blood_bank_officer` releases/discards/issues. RBAC is enforced by the shell
   guard; a stricter backend officer-gate is a later auth slice.

## When to update

Adding a new blood-bank page → table above. Whole-portal status →
`docs/portals.md` + `docs/features_delivered.md` (when requested). Phase 3
(donor recall/low-stock notifications, camps, patient-portal donor card, public
availability widget, analytics, eRaktKosh/NABH exports) lands new pages here.

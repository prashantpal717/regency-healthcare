# Active Portal Inventory — Regency Healthcare

This inventory lists the status, folder structure, and release state of all platform portals.

---

## Active Portals

| Portal | Status | Folder |
|---|---|---|
| Public marketing site         | ✅ Live | `frontend/app/(public)/` |
| Patient portal                | ✅ Live | `frontend/app/(portal)/portal/` |
| Caregiver subsystem (in patient portal) | ✅ Live | `frontend/app/(portal)/portal/caregiver/` |
| Doctor portal                 | ✅ Live | `frontend/app/(doctor)/doctor/` |
| Operations dashboard          | ✅ Live | `frontend/app/(admin)/operations/` |
| Pharmacy portal (MVP B1–B4)   | ✅ Live | `frontend/app/(admin)/pharmacy/` — main + `dispense/[id]` + `counter-display` (public) + `audit` |
| Patient pharmacy tracking     | ✅ Live | `frontend/app/(portal)/portal/pharmacy-orders/[id]/` |
| Nurse portal                  | 🟡 UI only (backend pending) | `frontend/app/(admin)/nurse/` |
| Front-desk portal             | ✅ Live | `frontend/app/(frontdesk)/frontdesk/` |
| Billing & Finance portal      | ✅ Live (E1–E6) | `frontend/app/(admin)/billing/` (config `/billing`, desk `/billing/{dashboard,accounts,day-close}`) · `routers/billing*.py` |
| Insurance / TPA portal        | ✅ Live (E6) | `frontend/app/(admin)/billing/claims/` · `routers/billing_claims.py` |
| Admin / grievance / staff hub | ✅ Live | `frontend/app/(admin)/admin/`, `staff-portal/` |
| Employee portal               | ⬜ Planned | — |
| Lab & Pathology portal (L1–L3) | ✅ Live | `frontend/app/(lab)/lab/` — worklist + `collection/[orderId]` + `accession` + `result-entry/[itemId]` + `validate/[reportId]` + `validations` + `qc` + `reagents` + `home-collections` + `histopath` + `report/[reportId]` + `audit`; public `(lab)/lab-display`; patient tracker `components/patient/LabTracker.tsx`. Backend: `routers/lab_portal.py` + `routers/lab_reports.py` · migrations `0021–0027` |
| Inventory portal              | ⬜ Planned | — |
| Super-admin portal            | ⬜ Planned | — |
| Vendor / Supplier portal      | ⬜ Planned | — |
| Blood Bank portal             | ⬜ Planned | — |
| Analytics / BI Dashboard      | ⬜ Planned | — |
| CSSD portal                   | ⬜ Planned | — |
| Referral Management           | ⬜ Planned | — |
| Dietitian / Nutrition portal  | ⬜ Planned | — |
| OT Management portal          | ⬜ Planned | — |

---

## Adding a planned portal
Run `/new-portal <name>` — it scaffolds the folder, local `CLAUDE.md`, layout, and sample page following all established conventions.

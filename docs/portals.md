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
| Nurse portal (IPD, P0–P4)     | ✅ Live | `frontend/app/(admin)/nurse/` — ward board · vitals · meds (MAR) · tasks · SBAR handover · care-plan/I-O/escalation. Backend: `routers/ipd_admissions.py` (`/api/ipd/*`) + `routers/nurse_portal.py` (`/api/nurse/*`); services `ipd_service`, `nurse_service`, `nurse_task_service`, `nurse_mar_service`, `nurse_chart_service`; migrations `0033–0037` |
| Front-desk portal             | ✅ Live | `frontend/app/(frontdesk)/frontdesk/` |
| Billing & Finance portal      | ✅ Live (E1–E6) | `frontend/app/(admin)/billing/` (config `/billing`, desk `/billing/{dashboard,accounts,day-close}`) · `routers/billing*.py` |
| Insurance / TPA portal        | ✅ Live (E6) | `frontend/app/(admin)/billing/claims/` · `routers/billing_claims.py` |
| Admin / grievance / staff hub | ✅ Live | `frontend/app/(admin)/admin/`, `staff-portal/` |
| Employee portal               | ⬜ Planned | — |
| Lab & Pathology portal (L1–L3) | ✅ Live | `frontend/app/(lab)/lab/` — worklist + `collection/[orderId]` + `accession` + `result-entry/[itemId]` + `validate/[reportId]` + `validations` + `qc` + `reagents` + `home-collections` + `histopath` + `report/[reportId]` + `audit`; public `(lab)/lab-display`; patient tracker `components/patient/LabTracker.tsx`. Backend: `routers/lab_portal.py` + `routers/lab_reports.py` · migrations `0021–0027` |
| Inventory portal              | ⬜ Planned | — |
| Super-admin portal            | ⬜ Planned | — |
| Vendor / Supplier portal      | ⬜ Planned | — |
| Blood Bank portal             | ✅ Live (Phases 0–3b) | `frontend/app/(blood-bank)/blood-bank/` — dashboard · donors `+[donorId]` · donations `+[donationId]` · screening · requests `+[requestId]` · camps · inventory · analytics. Public widget `(public)/blood-availability`; patient card `(portal)/portal/blood`. Backend: `routers/blood_bank.py` (`/api/blood-bank/*`); services `blood_donor_service` · `blood_inventory_service` · `blood_request_service` · `blood_analytics_service` · `blood_camp_service`; migrations `0038–0040` |
| Analytics / BI Dashboard      | ⬜ Planned | — |
| CSSD portal                   | ⬜ Planned | — |
| Referral Management           | ⬜ Planned | — |
| Dietitian / Nutrition portal  | ⬜ Planned | — |
| OT Management portal          | ⬜ Planned | — |

---

## Adding a planned portal
Run `/new-portal <name>` — it scaffolds the folder, local `CLAUDE.md`, layout, and sample page following all established conventions.

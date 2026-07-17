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
| Operations Command Centre     | ✅ Live (Jul 2026 redesign) | `frontend/app/(admin)/operations/` — command-centre home + `alerts` (action centre with lifecycle + HITL AI recommendations) + `flow` (ward bed board · capacity forecast · ED · OT). Shared components `frontend/components/operations/`. Backend: `routers/operations.py` (`/api/operations/*` incl. combined `/dashboard`); demo data `frontend/mocks/handlers/operations.ts` |
| Pharmacy portal (MVP B1–B4)   | ✅ Live | `frontend/app/(admin)/pharmacy/` — main + `dispense/[id]` + `counter-display` (public) + `audit` |
| Patient pharmacy tracking     | ✅ Live | `frontend/app/(portal)/portal/pharmacy-orders/[id]/` |
| Nurse portal (IPD, P0–P4)     | ✅ Live | `frontend/app/(admin)/nurse/` — ward board · vitals · meds (MAR) · tasks · SBAR handover · care-plan/I-O/escalation. Backend: `routers/ipd_admissions.py` (`/api/ipd/*`) + `routers/nurse_portal.py` (`/api/nurse/*`); services `ipd_service`, `nurse_service`, `nurse_task_service`, `nurse_mar_service`, `nurse_chart_service`; migrations `0033–0037` |
| Front-desk portal             | ✅ Live | `frontend/app/(frontdesk)/frontdesk/` |
| Billing & Finance portal      | ✅ Live (E1–E6) | `frontend/app/(admin)/billing/` (config `/billing`, desk `/billing/{dashboard,accounts,day-close}`) · `routers/billing*.py` |
| Insurance / TPA portal        | ✅ Live (E6) | `frontend/app/(admin)/billing/claims/` · `routers/billing_claims.py` |
| Admin / grievance / staff hub | ✅ Live | `frontend/app/(admin)/admin/`, `staff-portal/` |
| Employee portal (ESS)         | ✅ Live | `frontend/app/(employee)/employee/` — dashboard · profile · attendance · leave · payslips · `credentials` (ESS credentialing/privileges + CME). Backend `routers/employee.py` (`/api/employee/me/*`) |
| HR & Workforce ERP (admin)    | ✅ Live (MVP S0–S4.2 + Phase 3 moat) | `frontend/app/(admin)/hr/` — directory · `onboard` · `employees/[id]` · `leave` · `payroll` · `credentialing` · `rostering` · `duty` · `locum`. Backend: `routers/{hr,employee,payroll,credentialing,rostering,duty,locum}.py`; services `hr_service` · `employee_service` · `attendance_service` · `leave_service` · `payroll_service` · `statutory_service` · `statutory_export_service` · `credentialing_service` · `rostering_service` · `oncall_service` · `cme_service` · `locum_service`; migrations `0028–0032` (MVP) + `0041–0044` (Phase 3). Design: `docs/employee-hr-erp-portal-design.md` |
| Lab & Pathology portal (L1–L3) | ✅ Live | `frontend/app/(lab)/lab/` — worklist + `collection/[orderId]` + `accession` + `result-entry/[itemId]` + `validate/[reportId]` + `validations` + `qc` + `reagents` + `home-collections` + `histopath` + `report/[reportId]` + `audit`; public `(lab)/lab-display`; patient tracker `components/patient/LabTracker.tsx`. Backend: `routers/lab_portal.py` + `routers/lab_reports.py` · migrations `0021–0027` |
| Inventory portal              | ✅ Live (Phases 1–6) | `frontend/app/(admin)/inventory/` — dashboard · items · stores (P1); vendors · receive/GRN (P2); indents · cycle counts `+[id]` (P3); requisitions · purchase-orders · returns (P4); expiry · recalls · cold-chain · controlled (P5); analytics · forecasts (P6). General (non-drug) supply chain; drug stock stays in Pharmacy. Backend: `routers/inventory_portal.py` (`/api/inventory/*`); services `inventory_portal_service` · `inventory_procurement_service` · `inventory_movement_service` · `inventory_purchasing_service` · `inventory_compliance_service` · `inventory_analytics_service` · `inventory_forecast_service`; migrations `0054–0059` |
| Super-admin portal            | ⬜ Planned | — |
| Vendor / Supplier portal      | ⬜ Planned | — |
| Blood Bank portal             | ✅ Live (Phases 0–3b) | `frontend/app/(blood-bank)/blood-bank/` — dashboard · donors `+[donorId]` · donations `+[donationId]` · screening · requests `+[requestId]` · camps · inventory · analytics. Public widget `(public)/blood-availability`; patient card `(portal)/portal/blood`. Backend: `routers/blood_bank.py` (`/api/blood-bank/*`); services `blood_donor_service` · `blood_inventory_service` · `blood_request_service` · `blood_analytics_service` · `blood_camp_service`; migrations `0038–0040` |
| AI Voice Command Centre       | ✅ Live (Phases 1–3) | `frontend/app/(command-centre)/command-centre/` — Live Calls · Call History · Overview · Agent Health (light, aligned with the staff portals; `command_centre`/`admin`). Voice agent: Pipecat sidecar `voice/` (Exotel + Sarvam, port 8001). Backend: `routers/voice.py` (`/api/voice/*`); services `voice_service` · `voice_analytics_service`; job `voice_analytics_drain`; migration `0063`. Design `backend/ARCHITECTURE.md §16` |
| Analytics / BI Dashboard      | ✅ Live | `frontend/app/(admin)/analytics/` (`leadership_analytics`/`admin`). Backend: `routers/analytics.py` + `app/analytics/` LangGraph. Runbook: [`docs/runbooks/ai-analytics-platform-mvp-demo-runbook.md`](./runbooks/ai-analytics-platform-mvp-demo-runbook.md) |
| CSSD portal                   | ⬜ Planned | — |
| Referral Management           | ⬜ Planned | — |
| Dietitian / Nutrition portal  | ⬜ Planned | — |
| OT Management portal          | 🟡 OT slate live inside IPD | `/ipd/ot` (theatres + surgery bookings, `routers/ot.py`, migration `0076`); a full standalone OT portal remains planned |
| IPD (Inpatient) portal        | ✅ Live (through Phase 3 OT slate) | `frontend/app/(admin)/ipd/` — admissions · beds · transfers · discharges · housekeeping · reports · `ot` (slim OT slate: theatres + surgery bookings). Backend: `routers/ipd_admissions.py` (`/api/ipd/*`) + `routers/ot.py`; migrations incl. `0069`, `0074`, `0076`. Design: [`docs/ipd-portal-design.md`](./ipd-portal-design.md) |

---

## Adding a planned portal
Run `/new-portal <name>` — it scaffolds the folder, local `CLAUDE.md`, layout, and sample page following all established conventions.

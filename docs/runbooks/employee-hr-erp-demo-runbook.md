# Employee / HR & Workforce ERP — Demo Runbook

> Presentation-ready click-through for the Regency MVP demo. Pairs with the
> build plan in [`employee-hr-erp-portal-design.md`](../employee-hr-erp-portal-design.md).
> Scope shown: **S0–S4.2** — employee master, attendance, leave,
> full-statutory payroll (PF/ESIC/PT/LWF/TDS + Form 16/24Q), ESS, and the
> healthcare-moat teasers.

---

## 0. Setup (once)

```bash
# Backend (Postgres + Redis running)
cd backend && python seed.py            # seeds the full demo dataset
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend && npm run dev               # real backend
# …or npm run dev:mock for a backend-free walkthrough (MSW)
```

The seed produces, for the HR programme:
- **3 branches** (Kanpur · Lucknow · Gorakhpur), departments (Nursing/ICU/Admin), designations.
- **13 employees** — ~12 consultants (from real doctor records) + 1 staff nurse (Anita Verma), each with an **NMC / nursing-council registration**; **2+ expire within 30 days** (the hook).
- **Shifts + rolling roster**, a **week of attendance**, a **pending leave request** (manager queue), opening **leave balances**.
- A **finalised payroll run for last month**: 13 payslips, gross ≈ ₹18.3L, statutory PF/ESIC auto-applied, **12 consultants with TDS**; **24Q** shows 12 deductees.

## 1. Demo credentials (staff sign-in → `/staff-login`)

| Role | Username | Password |
|---|---|---|
| HR Manager | `hr@regencyhealth.co.in` | `HrManager@4321` |
| Payroll Admin | `payroll@regencyhealth.co.in` | `Payroll@4321` |
| Employee (ESS — Anita, nurse) | `employee@regencyhealth.co.in` | `Employee@4321` |
| Admin (sees everything) | `admin@regencyhealth.co.in` | `Admin@4321` |

---

## 2. Storyboard (≈ 8 min)

### Act 1 — HR & the personal file (sign in as HR / Admin)
1. **Staff Portal** → open the **HR & Workforce** card → `/hr` **Employee Directory**.
   - Search by name/code; filter by branch. *"One directory across all three hospitals."*
2. Open an employee → **personal file**: professional + personal, **staff health/immunisation (NABH HRM.9)**, **statutory IDs are masked** (PAN `XXXXXX…`, Aadhaar/bank last-4). *"DPDP-minimised — full numbers are never stored."*
3. **Onboard** → create a nurse in seconds (branch, department, designation, employment type).

### Act 2 — The healthcare hook 🪝
4. On a clinical file, show **Licences & registrations** with the **expiry countdown** — at least two read **"expiring in <30 days"** (amber/red). *"No generic HRMS tracks NMC/council renewals — this is built for a hospital."*

### Act 3 — Attendance & leave
5. `/hr/leave` → **approval queue** has a pending request → **Approve**. *"Balance is deducted server-side; insufficient balance is blocked."*
6. (ESS later) employee sees the approved leave + updated balance.

### Act 4 — Full statutory payroll (sign in as Payroll / Admin)
7. `/hr/payroll` → the **finalised run** for last month: 13 payslips, totals in ₹.
8. Expand the run → **Statutory summary** (PF/ESIC, **employee vs employer**) → **download PF ECR** (EPFO `#~#~` layout) and **ESIC CSV**.
9. **24Q** quarterly panel → 12 deductees, total TDS → **download 24Q CSV**.
   - *"Rates are effective-dated, table-driven config — data, not code — so PT/LWF/TDS update without a deploy."* (UP cities correctly levy **no PT**.)

### Act 5 — Employee Self-Service (sign in as `employee@`)
10. `/employee` dashboard → **My Profile**, **Attendance** (summary + records), **Leave** (balances + apply + cancel), **Payslips**.
11. Open a payslip → **print-friendly bilingual payslip**; **Form 16** card → **download Part B** computation sheet.
12. Toggle **EN ⇄ हिंदी** anywhere — every screen is bilingual.

---

## 3. Talking points / proof

- **Reuses the platform:** one audit trail (`audit_logs`), one consent/DPDP model, one i18n system, one auth/RBAC — the HR portal slotted into the existing monorepo, not a bolt-on.
- **Compliance by construction:** every HR mutation is audited; PII minimised + masked; role-gated (HR vs payroll vs employee).
- **The moat:** licence-renewal tracking today; credentialing & privileging + 24×7 clinical rostering with skill-mix safety are the Phase-3 differentiators no Indian HRMS bundles.

## 4. Honest caveats (say them — they build trust)

- Statutory **rates/slabs are illustrative defaults** pending verification against EPFO / ESIC / state / Income-Tax portals.
- Export files are **spec-shaped** — validate via the official **NSDL FVU / EPFO / ESIC** utilities before actual filing; **Form 16 Part A (TRACES)** is portal-issued.
- Deferred (post-MVP): attendance v2 (geo/face/biometric/WhatsApp), recruitment/onboarding, performance/OKR, and the Phase-3 healthcare-moat modules.

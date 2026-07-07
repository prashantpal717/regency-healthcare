# Domain: HR & Workforce

HR/ESS ERP: employee master, attendance/leave, statutory payroll, and the
Phase-2/3 modules (credentialing, rostering, duty, locum, NABH pack,
recruitment, performance, training, onboarding, reimbursements, loans,
exits, attrition, HR copilot).

| Layer | Owns |
|---|---|
| Routers | `hr.py` · `employee.py` · `payroll.py` · `credentialing.py` · `rostering.py` · `duty.py` · `locum.py` · `nabh.py` · `recruitment.py` · `hr_copilot.py` · `performance.py` · `training.py` · `onboarding.py` · `reimbursement.py` · `loan.py` · `exit_.py` · `attrition.py` |
| Services | `hr` · `employee` · `attendance` · `leave` · `payroll` · `statutory` · `statutory_export` · `credentialing` · `rostering` · `oncall` · `cme` · `locum` (+ one per Phase-2 module) |
| Frontend | Admin: `frontend/app/(admin)/hr/**` (see its `CLAUDE.md`) · ESS: `frontend/app/(employee)/**` |
| Migrations | `0028–0032` (MVP) · `0041–0044` (Phase 3) · `0045–0053` (Phase 2 modules) |

**Key contracts**
- All AI touchpoints (resume parsing, attrition, payroll anomalies,
  performance summaries) are HITL-gated — no auto-save.
- Money in integer paise; statutory PII (Aadhaar/PAN/bank) encrypted.
- Roles: `hr_manager` / `payroll_admin` / `finance` / `employee` / `admin`.

**Deep docs:** [`docs/employee-hr-erp-portal-design.md`](../employee-hr-erp-portal-design.md) ·
[`backend/ARCHITECTURE.md §14`](../../backend/ARCHITECTURE.md) ·
runbook [`../runbooks/employee-hr-erp-demo-runbook.md`](../runbooks/employee-hr-erp-demo-runbook.md).

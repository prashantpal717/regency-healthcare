# HR & Workforce ERP (admin) — Claude Code Context

<!-- Split out of (admin)/CLAUDE.md on 2026-07-07 (ADR 0008) so HR context only
     loads for HR work. Parent (admin)/CLAUDE.md still supplies shell/guard/
     polling conventions. -->

Staff-side HR programme (MVP S0–S4.2 + Phase 2 + Phase 3 moat). ESS
(employee-facing) lives in `(employee)/` — this folder is the HR-admin side.
Design: [`docs/employee-hr-erp-portal-design.md`](../../../../docs/employee-hr-erp-portal-design.md).

## Local Inventory

| Path | Guard | Backend | Status |
|---|---|---|---|
| `/hr`                    | `hr_manager, admin` | `hrApi.listEmployees` → `routers/hr.py` | ✅ Directory |
| `/hr/onboard`            | `hr_manager, admin` | `hrApi.createEmployee` | ✅ Manual employee creation |
| `/hr/employees/[id]`     | `hr_manager, admin` | `hrApi.getEmployee` | ✅ Employee profile |
| `/hr/leave`              | `hr_manager, admin` | `hrApi.{leaveQueue,decideLeave}` | ✅ Leave queue + decisions |
| `/hr/payroll`            | `payroll_admin, finance, admin` | `payrollApi.*` → `routers/payroll.py` | ✅ Runs + statutory exports (ECR/ESIC) |
| `/hr/payroll/anomalies`  | `payroll_admin, finance, admin` | `routers/payroll.py` | ✅ Statistical + LLM scan, **HITL** ack/dismiss |
| `/hr/credentialing`      | `hr_manager, admin` | `routers/credentialing.py` | ✅ P3.S1 credentialing/privileging HITL |
| `/hr/rostering`          | `hr_manager, admin` | `routers/rostering.py` | ✅ P3.S2 skill-mix safety board |
| `/hr/duty`               | `hr_manager, admin` | `routers/duty.py` | ✅ P3.S3 on-call rota + CME tracker |
| `/hr/locum`              | `hr_manager, admin` | `routers/locum.py` | ✅ P3.S4 locum engagements + per-session pay |
| `/hr/nabh`               | `hr_manager, admin` | `routers/nabh.py` | ✅ NABH HRM evidence pack |
| `/hr/recruitment`        | `hr_manager, admin` | `routers/recruitment.py` | ✅ ATS + **AI resume parsing, HITL** |
| `/hr/copilot`            | `hr_manager, admin` | `routers/hr_copilot.py` | ✅ Advisory read-only AI chat |
| `/hr/performance`        | `hr_manager, admin` | `routers/performance.py` | ✅ PMS cycles/appraisals, **AI-summary HITL** |
| `/hr/training`           | `hr_manager, admin` | `routers/training.py` | ✅ L&D catalogue/sessions/roster |
| `/hr/onboarding`         | `hr_manager, admin` | `routers/onboarding.py` | ✅ Pre-join checklist + doc-verification gate |
| `/hr/reimbursements`     | `hr_manager, payroll_admin, finance, admin` | `routers/reimbursement.py` | ✅ Approve/reduce/reject/pay |
| `/hr/loans`              | `hr_manager, payroll_admin, finance, admin` | `routers/loan.py` | ✅ Approve → disburse → EMI schedule |
| `/hr/exits`              | `hr_manager, payroll_admin, finance, admin` | `routers/exit_.py` | ✅ Exit + auto-FnF capstone |
| `/hr/attrition`          | `hr_manager, admin` | `routers/attrition.py` | ✅ Flight-risk scan + **AI retention HITL** |

## Local Invariants

1. **Guard wrap:** every page wraps in `<AdminGuard allow={[...]}>` with the
   roles above (payroll/money pages add `payroll_admin` / `finance`).
2. **i18n:** each HR module has its **own** namespace (`t.credentialing.*`,
   `t.duty.*`, `t.attrition.*`, `t.copilot.*`, …) — not a shared `t.hr.*`.
   Both `en.ts` and `hi.ts`, identical key structure.
3. **HITL everywhere AI appears:** resume parsing, attrition briefings,
   payroll anomalies, performance summaries — accept/acknowledge gates, no
   auto-save (root hard rule).
4. **Money is integer paise** (loans, reimbursements, payroll, locum pay);
   render with `formatINR` (ADR 0004).
5. **Statutory PII** (Aadhaar/PAN/bank) is encrypted — never log or echo it.

## When to update

New HR page → table above. Whole-module status → `docs/portals.md` +
`docs/features_delivered.md` (only when requested).

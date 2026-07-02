# Employee Self-Service (ESS) Portal — Claude Code Context

Employee / HR & Workforce ERP portal (HR programme). Blueprint:
[`docs/employee-hr-erp-portal-design.md`](../../../docs/employee-hr-erp-portal-design.md).

Refer to the `document-fullstack-codebase` skill
(`references/frontend-standards.md`) for component, state, query-key, i18n
and MSW standards.

## Local Inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/employee` | `employee/page.tsx` | `EmployeeGuard` (employee, hr_manager, payroll_admin, admin) | `employeeApi.dashboard` | ✅ Live (dashboard) |
| `/employee/credentials` | `employee/credentials/page.tsx` | `EmployeeGuard` | `employeeApi.my{Credentialing,Privileges,Cme}` | ✅ Live (HR P3 — ESS credentialing status + privileges + CME card) |
| `/employee/performance` | `employee/performance/page.tsx` | `EmployeeGuard` | `performanceApi.{myAppraisals,submitSelfReview}` | ✅ Live (HR Phase 2 — ESS appraisal self-review) |
| `/employee/training` | `employee/training/page.tsx` | `EmployeeGuard` | `trainingApi.myTraining` | ✅ Live (HR Phase 2 — ESS training records + renewal dates) |
| `/employee/reimbursements` | `employee/reimbursements/page.tsx` | `EmployeeGuard` | `reimbursementApi.{myClaims,createClaim,submitClaim}` | ✅ Live (HR Phase 2 — ESS expense claims: create/submit/track) |
| `/employee/loans` | `employee/loans/page.tsx` | `EmployeeGuard` | `loanApi.{myLoans,requestLoan,cancelLoan}` | ✅ Live (HR Phase 2 — ESS loan/advance requests + EMI schedule) |

Live ESS pages: `/employee/{profile,attendance,leave,payslips,credentials}`.
Still **disabled** in the shell (`ready: false`): `/licenses`, `/roster` —
flip `ready: true` on the employee entry in `lib/staff/registry.ts` when
they land. ESS reads for
on-call / locum exist on `employeeApi` (`myOnCall` / `myLocum`) but have no
dedicated page yet.

## Local Invariants

1. **Guard wrap:** the shell (`employee/layout.tsx`) wraps everything in
   `<EmployeeGuard>`. HR-admin-only pages must additionally gate with
   `<HRGuard>`; payroll pages with `<PayrollGuard>`.
2. **Shell, not duplicate chrome:** `employee/layout.tsx` renders the unified
   `<StaffShell portalId="employee">` (accent `blue`, nav from
   `lib/staff/registry.ts`, ESS bell in the topbar slot). Never add a second
   header or a standalone Sign Out button (see
   `docs/portal-design-system.md` §5).
3. **i18n namespace:** all strings live under `t.employee.*` in BOTH
   `lib/i18n/en.ts` and `hi.ts` (parity enforced by TS).
4. **HITL + DPDP:** any AI-assisted mutation (resume parsing, attrition,
   anomaly detection in later phases) passes the accept/reject gate; HR
   mutations write to `audit_logs`; statutory PII (Aadhaar/PAN/bank) is
   encrypted — see root `CLAUDE.md` hard rules.
5. **Backend pending:** S0 is frontend-only. The dashboard runs off an MSW
   stub. `TODO(prashant): swap employeeApi to the real ESS endpoint at S1.`

## Roles (HR programme)

| Role | Reaches | Backend dep |
|---|---|---|
| `employee` | ESS (own data) | `get_current_employee` |
| `hr_manager` | ESS + HR admin | `get_current_hr` |
| `payroll_admin` | ESS + payroll | `get_current_payroll` |
| `admin` | everything | — |

## When to update

Adding a new ESS page → table above + flip its nav item to `ready: true`
on the employee entry in `lib/staff/registry.ts`. Adding a whole new
module → update
`docs/portals.md` + `frontend/ARCHITECTURE.md` (when requested).

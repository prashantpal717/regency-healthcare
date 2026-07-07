# Domain: Nursing & IPD (inpatient)

Two linked surfaces on one ADT core: the nurse portal (ward board, vitals,
MAR 5-rights, tasks, SBAR handover, care-plan/I-O/escalation — IPD P0–P4)
and the IPD coordination portal (admissions desk, beds, transfers,
discharges, housekeeping, reports, OT slate — Phases 1–3).

| Layer | Owns |
|---|---|
| Routers | `nurse_portal.py` (`/api/nurse/*`) · `ipd_admissions.py` (`/api/ipd/*`) · `ot.py` (OT slate) |
| Services | `ipd` · `nurse` · `nurse_task` · `nurse_mar` · `nurse_chart` · `ipd_analytics` |
| Models | `models/ipd.py` · `models/nursing.py` · `models/ot.py` |
| Frontend | `frontend/app/(admin)/nurse/**` · `frontend/app/(admin)/ipd/**` · doctor IPD canvas `/doctor/ipd/**` · front-desk admissions `/frontdesk/admissions/**` |
| Migrations | `0033–0037` (nursing P0–P4) · `0069` (admission desk) · `0074` (discharge workflows) · `0076` (OT slate) |

**Key contracts**
- MAR follows the 5-rights; NEWS2 scoring drives the escalations strip.
- Discharge summaries are AI-drafted but HITL-gated (doctor accepts).
- Roles: `nurse` · `ipd_coordinator` · `housekeeping` (+ `doctor`,
  `front_desk`, `admin` on specific pages).

**Deep docs:** [`docs/ipd-portal-design.md`](../ipd-portal-design.md) ·
leadership pack [`docs/ipd-mvp-leadership-pack.md`](../ipd-mvp-leadership-pack.md).

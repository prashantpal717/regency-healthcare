# Docs Index — Regency Healthcare

<!-- Created 2026-07-07 (ADR 0008). This replaced the root
     CODE_DOCUMENTATION_REPORT.md as the docs index. Tier 3: nothing here
     auto-loads — sessions open these on demand. -->

One page. Every doc, organised by **scope** (platform / domain / portal),
**type** (reference / design / runbook / decision), and **lifecycle**
(living = updated as features land · frozen = point-in-time · historical).

## Operational reference (living — update as features land)

| Doc | What it holds |
|---|---|
| [`portals.md`](./portals.md) | **SSOT** for portal inventory: status, paths, backend surfaces, migrations |
| [`features_delivered.md`](./features_delivered.md) | Feature-by-feature delivery state |
| [`api_reference.md`](./api_reference.md) | Endpoint reference. ⚠️ Last verified 2026-06-26 — may lag the WhatsApp/IPD/OT work (Not Verified row-by-row) |
| [`database_schema.md`](./database_schema.md) | Tables, ORM config, migration approach. ⚠️ Same 2026-06-26 era |
| [`config_and_env.md`](./config_and_env.md) | Backend + frontend `.env` reference |
| [`scripts_and_commands.md`](./scripts_and_commands.md) | Quick-start, Makefile tasks, seeders |
| [`testing_coverage.md`](./testing_coverage.md) | Test framework + coverage gates |
| [`known_issues.md`](./known_issues.md) | TODOs, stubs, drift, troubleshooting |
| [`changelog.md`](./changelog.md) | Milestone-by-milestone history |
| [`compliance.md`](./compliance.md) | DPDP / IT-Act posture **as implemented**, with explicit gaps (ABDM = stub) |

## Domain indexes (living) — [`domains/`](./domains/)

Thin "who owns what" routing tables per domain. Start here to locate code.

## Decisions (append-only) — [`adr/`](./adr/)

Numbered ADRs for locked, hard-to-reverse decisions. Never edit an
accepted ADR — supersede it.

## Designs & blueprints (frozen at design-lock; kept flat†)

| Doc | Portal / feature |
|---|---|
| [`billing-payments-portal-design.md`](./billing-payments-portal-design.md) | Billing & Finance (E1–E6) |
| [`lab-pathology-portal-design.md`](./lab-pathology-portal-design.md) | Lab & Pathology (L1–L3) |
| [`employee-hr-erp-portal-design.md`](./employee-hr-erp-portal-design.md) | HR & Workforce ERP |
| [`ipd-portal-design.md`](./ipd-portal-design.md) | IPD / inpatient (+ [`ipd-mvp-leadership-pack.md`](./ipd-mvp-leadership-pack.md) pitch pack) |
| [`dual-mode-scheduling-design.md`](./dual-mode-scheduling-design.md) | OPD tokens + Teleconsult slots |
| [`portal-design-system.md`](./portal-design-system.md) | Shared staff-portal chrome/design system |
| [`aria-booking-flow.md`](./aria-booking-flow.md) | Aria in-chat booking state machine |
| [`whatsapp-aria-implementation-plan.md`](./whatsapp-aria-implementation-plan.md) | Aria on WhatsApp |
| [`ai-analytics-platform-phase2-build-plan.md`](./ai-analytics-platform-phase2-build-plan.md) | Leadership analytics build plan |

<!-- † Design docs stay at docs/ root rather than a designs/ subfolder:
     application-code comments (models, migrations, components) cite these
     paths, and code is read-only to doc refactors (ADR 0008). Moving them
     would strand those pointers. -->

## Runbooks (living) — [`runbooks/`](./runbooks/)

| Doc | Demo |
|---|---|
| [`runbooks/employee-hr-erp-demo-runbook.md`](./runbooks/employee-hr-erp-demo-runbook.md) | HR ERP click-through |
| [`runbooks/ai-analytics-platform-mvp-demo-runbook.md`](./runbooks/ai-analytics-platform-mvp-demo-runbook.md) | Analytics MVP demo |
| [`runbooks/feedback-ecosystem-demo-runbook.md`](./runbooks/feedback-ecosystem-demo-runbook.md) | Every feedback journey, click-through from zero |

## Archive (historical — do not update) — [`archive/`](./archive/)

| Doc | Why archived |
|---|---|
| [`archive/ai-analytics-platform-phase0-discovery.md`](./archive/ai-analytics-platform-phase0-discovery.md) | Superseded discovery notes |
| [`archive/ai-analytics-platform-phase1-research.md`](./archive/ai-analytics-platform-phase1-research.md) | Superseded research notes |

## Where NOT to look

- Root `CODE_DOCUMENTATION_REPORT.md` — legacy pointer to this file.
- Root `ARCHITECTURE.md` — 1-page system index (companion, not content).
- Deep subsystem maps live next to code: `backend/ARCHITECTURE.md` ·
  `frontend/ARCHITECTURE.md` · `voice/README.md`.

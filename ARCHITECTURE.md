# Regency Healthcare — Architecture Index

**This file is a 1-page index.** Architecture details live in scoped
docs alongside the code they describe. The index exists so a new
developer can find what they need in under 60 seconds without reading
a 1,000-line monolith.

For working rules Claude Code loads automatically, see
[`CLAUDE.md`](./CLAUDE.md).
For everything delivered to date + full API tables + env vars + scripts
+ tests + TODOs, see
[`CODE_DOCUMENTATION_REPORT.md`](./CODE_DOCUMENTATION_REPORT.md).
For quick-start + demo creds, see [`README.md`](./README.md).

---

## What this system is

A full-stack hospital + patient experience platform for Regency
Healthcare (Kanpur / Lucknow / Gorakhpur). MVP-scope monorepo holding
multiple portals that will be deployed independently in production:

| Audience | Portal | Live? |
|---|---|---|
| Visitors  | Public marketing + appointment + grievance + in-chat Aria booking | ✅ |
| Patients  | Patient portal (incl. caregiver subsystem + pharmacy order tracking + lab tracker) | ✅ |
| Doctors   | Doctor portal (queue, canvas, SOAP, e-Rx, IPD, schedule) | ✅ |
| Pharmacy  | 3-lane queue · validation pipeline · FEFO dispensing · emergency · inventory · substitution · token display · audit (MVP B1–B4) | ✅ |
| Front desk| Reception dashboard, register/search, OPD/Teleconsult booking + walk-in, check-in, fee collection (M19.10) | ✅ |
| Billing & Finance | Tariff/payer config · billing desk · IPD running bills + packages · insurance/TPA cashless claims (E1–E6) | ✅ |
| Lab / Pathology | Worklist · collection · accession · result entry · validation/sign-out · QC · reagents · home-collection · histopath · NABL print · public display (L1–L3) | ✅ |
| Admin     | Operations dashboard, grievance queue, staff hub | ✅ |
| Nursing   | IPD ward board, vitals, MAR (5-rights), tasks, SBAR handover, care-plan/I-O/escalation (P0–P4) | ✅ |
| Employee / Inventory / Super-admin | Planned | ⬜ |

Single source of truth for portal status + paths: [`docs/portals.md`](./docs/portals.md).

Cross-cutting: AI features (Aria chatbot, doctor-portal HITL streaming,
patient health-insights pipeline), DPDP-Act-2023-compliant consent
capture, append-only audit logs, hierarchical caregiver "acting-for"
context.

---

## Top-level stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 14.2.4 (App Router) · TS 5 · Tailwind 3.4 · TanStack Query 5 · Zustand · MSW · shadcn/ui |
| Backend  | FastAPI ≥ 0.111 · SQLAlchemy 2 async · Alembic · Pydantic 2 · structlog · APScheduler |
| Data     | PostgreSQL 16 (prod) / SQLite (dev) · Redis 7 (optional, in-memory fallback) · Meilisearch v1.7 |
| AI       | Anthropic Claude (doctor-portal HITL) · OpenAI GPT-4o-mini + LangChain + LangGraph (Aria + health insights) · BM25 vectorless RAG |
| Auth     | JWT HS256 · mobile OTP (patient) · username+password (staff) · `X-Acting-For` header for caregiver context |
| Compliance | DPDP Act 2023 · IT Act 2000 · audit middleware · consent middleware |

---

## High-level data flow

```
                    Browser (Next.js 14 SSR/CSR)
                          │  fetch (JSON + SSE)
                          ▼
                   /api/* rewrites
                          │
        ┌─────────────────┼──────────────────┐
        ▼                 ▼                  ▼
   FastAPI app        Redis            Meilisearch
   (Routers           (OTP             (doctor/patient
    + Services        cache,            search index)
    + ORM async)      sessions)
        │
        ▼
   PostgreSQL or          Anthropic API
   SQLite (dev)           OpenAI API (Aria + health insights)
                          ↳ DemoClient/stub when no key set
```

---

## Where to look (the scoped-doc map)

### Frontend
| Working in… | Auto-loaded `CLAUDE.md` | Deep reference |
|---|---|---|
| `frontend/**`                  | [`frontend/CLAUDE.md`](./frontend/CLAUDE.md) | [`frontend/ARCHITECTURE.md`](./frontend/ARCHITECTURE.md) |
| `frontend/app/(public)/**`     | [`frontend/app/(public)/CLAUDE.md`](./frontend/app/(public)/CLAUDE.md) | — |
| `frontend/app/(portal)/**`     | [`frontend/app/(portal)/CLAUDE.md`](./frontend/app/(portal)/CLAUDE.md) | — |
| `frontend/app/(doctor)/**`     | [`frontend/app/(doctor)/CLAUDE.md`](./frontend/app/(doctor)/CLAUDE.md) | — |
| `frontend/app/(admin)/**`      | [`frontend/app/(admin)/CLAUDE.md`](./frontend/app/(admin)/CLAUDE.md) | — |
| `frontend/app/(frontdesk)/**`  | [`frontend/app/(frontdesk)/CLAUDE.md`](./frontend/app/(frontdesk)/CLAUDE.md) | — |
| `frontend/app/(lab)/**`        | [`frontend/app/(lab)/CLAUDE.md`](./frontend/app/(lab)/CLAUDE.md) | — |

### Backend
| Working in… | Auto-loaded `CLAUDE.md` | Deep reference |
|---|---|---|
| `backend/**`                   | [`backend/CLAUDE.md`](./backend/CLAUDE.md) | [`backend/ARCHITECTURE.md`](./backend/ARCHITECTURE.md) |
| `backend/app/routers/**`       | [`backend/app/routers/CLAUDE.md`](./backend/app/routers/CLAUDE.md) | — |
| `backend/app/services/**`      | [`backend/app/services/CLAUDE.md`](./backend/app/services/CLAUDE.md) | — |
| `backend/app/models/**`        | [`backend/app/models/CLAUDE.md`](./backend/app/models/CLAUDE.md) | — |

---

## Slash commands (`.claude/commands/`)

| Command | What it does |
|---|---|
| `/add-endpoint <domain>`             | Scaffolds backend router + service + schema + tests + migration |
| `/add-portal-page <portal> <name>`   | Scaffolds a frontend page with all portal conventions baked in |
| `/new-portal <name>`                 | Bootstraps a new portal folder with chrome + scoped `CLAUDE.md` |
| `/doc-feature <feature>`             | Updates docs after a feature lands (right scoped files) |
| `/audit-portal <portal>`             | Verifies a portal follows its own `CLAUDE.md` rules |

---

## Cross-cutting topics (where to find each)

| Topic | Location |
|---|---|
| Auth model + JWT contract + caregiver acting-for | [`backend/ARCHITECTURE.md §3`](./backend/ARCHITECTURE.md#3-authentication) |
| Middleware stack (request-id / audit / consent) | [`backend/ARCHITECTURE.md §2`](./backend/ARCHITECTURE.md#2-middleware-stack) |
| AI streaming protocol (SSE event types) | [`frontend/app/(doctor)/CLAUDE.md`](./frontend/app/(doctor)/CLAUDE.md) — "Streaming SSE" |
| Aria chatbot (LangGraph + BM25 RAG) | [`backend/ARCHITECTURE.md §7.2`](./backend/ARCHITECTURE.md#72-aria-chatbot-apparia) |
| Patient health-insights pipeline | [`backend/ARCHITECTURE.md §7.3`](./backend/ARCHITECTURE.md#73-patient-health-insights-pipeline-appaihealth_insights) |
| Background jobs + lifespan contract | [`backend/ARCHITECTURE.md §1`](./backend/ARCHITECTURE.md#1-lifespan--startup-contract) and `§8` |
| Caregiver subsystem schema (0009 + 0010) | [`backend/ARCHITECTURE.md §11`](./backend/ARCHITECTURE.md#11-cross-cutting-concerns) + [`docs/database_schema.md §3.2`](./docs/database_schema.md) |
| Caregiver-aware cache keys (frontend) | [`frontend/app/(portal)/CLAUDE.md`](./frontend/app/(portal)/CLAUDE.md) |
| HITL gate pattern | [`frontend/app/(doctor)/CLAUDE.md`](./frontend/app/(doctor)/CLAUDE.md) |
| i18n parity rule | Root [`CLAUDE.md`](./CLAUDE.md) + [`frontend/CLAUDE.md`](./frontend/CLAUDE.md) |
| Public site routes + transformers | [`frontend/app/(public)/CLAUDE.md`](./frontend/app/(public)/CLAUDE.md) |
| Operations dashboard + metrics jitter | [`backend/ARCHITECTURE.md §8`](./backend/ARCHITECTURE.md#8-background-jobs-apptasks) + [`frontend/app/(admin)/CLAUDE.md`](./frontend/app/(admin)/CLAUDE.md) |
| Grievance system | [`backend/ARCHITECTURE.md §4`](./backend/ARCHITECTURE.md#4-routers-24-total-mounted-in-mainpy) + [`frontend/app/(admin)/CLAUDE.md`](./frontend/app/(admin)/CLAUDE.md) |
| Search backend (Meilisearch) | [`backend/ARCHITECTURE.md §9`](./backend/ARCHITECTURE.md#9-search-backend-meilisearch) |
| Pharmacy MVP (3-lane queue · FEFO · validation · emergency · inventory · substitution · token display · audit) | [`backend/ARCHITECTURE.md §12`](./backend/ARCHITECTURE.md#12-pharmacy-mvp) + [`docs/features_delivered.md §1.16`](./docs/features_delivered.md) + [`frontend/app/(admin)/CLAUDE.md`](./frontend/app/(admin)/CLAUDE.md) |
| Testing strategy | [`backend/ARCHITECTURE.md §10`](./backend/ARCHITECTURE.md#10-testing) + [`docs/testing_coverage.md`](./docs/testing_coverage.md) |
| DPDP / IT Act compliance | [`docs/compliance.md`](./docs/compliance.md) + root [`CLAUDE.md`](./CLAUDE.md) hard rules + [`backend/ARCHITECTURE.md §11`](./backend/ARCHITECTURE.md#11-cross-cutting-concerns) |
| Billing & Finance (paise ledger, tariffs, IPD, TPA claims) | [`docs/billing-payments-portal-design.md`](./docs/billing-payments-portal-design.md) + [`docs/domains/billing.md`](./docs/domains/billing.md) |
| Lab & Pathology (orders, QC, NABL, histopath) | [`docs/lab-pathology-portal-design.md`](./docs/lab-pathology-portal-design.md) + [`docs/domains/pathology.md`](./docs/domains/pathology.md) |
| Front Desk (reception, walk-in, check-in, fee) | [`frontend/app/(frontdesk)/CLAUDE.md`](./frontend/app/(frontdesk)/CLAUDE.md) + [`docs/changelog.md`](./docs/changelog.md) (M19.10) |
| Dual-mode scheduling (OPD tokens + Teleconsult slots) | [`docs/dual-mode-scheduling-design.md`](./docs/dual-mode-scheduling-design.md) |
| Per-domain ownership indexes | [`docs/domains/`](./docs/domains/) |

---

## Documentation discipline

Knowledge layers (load only what the task needs):

- **L0/L1 — Root `CLAUDE.md`** identity + hard rules (auto-loaded) and
  this index (on demand). ~1 page.
- **L2 — [`docs/domains/`](./docs/domains/)** thin per-domain routing
  tables ("who owns what"). Read to locate code in a domain fast.
- **L3 — `<subsystem>/ARCHITECTURE.md` + `docs/*-design.md` + `docs/api_reference.md`**
  deep system maps. Read on demand.
- **L4 — `docs/changelog.md`, `knowledge_base/`, [`docs/adr/`](./docs/adr/)**
  reference/history. Never auto-load; ADRs explain locked decisions.

Per-file roles:

- **Root `ARCHITECTURE.md`** (this file) — index only. ~1 page.
- **`CLAUDE.md` files** — auto-loaded rules + conventions. Small,
  scoped, ≤ 150 lines each. Anti-patterns are more useful than
  positive rules. Detailed standards live in the
  `document-fullstack-codebase` skill.
- **`<subsystem>/ARCHITECTURE.md`** — deep system maps. Read on demand.
  Re-organise as the subsystem grows.
- **`CODE_DOCUMENTATION_REPORT.md`** — delivery state + API reference +
  data models + env + scripts + tests + TODOs + changelog. One
  comprehensive doc, updated as features land.
- **`README.md`** — humans-onboarding-the-project doc. Quick-start +
  demo creds + cities + emergency phone + cross-links.

When adding a new feature: the `document-fullstack-codebase` skill —
vendored in-repo at [`.claude/skills/document-fullstack-codebase/`](./.claude/skills/document-fullstack-codebase/SKILL.md)
so Claude Code loads it in sandbox/web sessions (not only the desktop
app) — carries the detailed standards; run `/doc-feature <feature>`
after the feature lands to route doc updates to the right scoped file
automatically.

**Drift-guard:** `make docs-check` (`scripts/check_docs.py`, also a CI
job) fails the build on broken relative links, filename case traps, and
stale monolith `§NN` anchors — the exact regressions this audit cleaned
up. Run it before pushing doc changes.

---

## Adding a new portal (the future-portals list)

For each upcoming portal in `{employee, inventory, super_admin}`:

1. Run `/new-portal <name>` (frontend scaffold + `CLAUDE.md`).
2. Run `/add-endpoint <name>` for each backend route surface needed.
3. Update root `CLAUDE.md` portal inventory table.
4. Update [`docs/features_delivered.md`](./docs/features_delivered.md) §1.
5. Don't touch this index file unless cross-cutting plumbing changed.

---

*Last refreshed: 2026-06-04 (Front Desk M19.10 + Billing & Finance E1–E6
+ Lab & Pathology L1–L3 marked live; portal table, scoped-doc map, and
cross-cutting index reconciled against implementation; migration head
0027). This file is intentionally short — drift checks come from
re-running `/audit-portal` and `/doc-feature`, not from re-reading.*

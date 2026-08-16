# Saral Healthcare — Architecture Index

**This file is a 1-page index.** Architecture details live in scoped
docs alongside the code they describe. The index exists so a new
developer can find what they need in under 60 seconds without reading
a 1,000-line monolith.

For working rules Claude Code loads automatically, see
[`CLAUDE.md`](./CLAUDE.md).
For everything delivered to date + full API tables + env vars + scripts
+ tests + TODOs, start at the docs index
[`docs/README.md`](./docs/README.md).
For quick-start + demo creds, see [`README.md`](./README.md).

---

## What this system is

A full-stack hospital + patient experience platform for Saral
Healthcare (Kanpur / Lucknow / Gorakhpur). MVP-scope monorepo holding
multiple portals that will be deployed independently in production.

**Portal inventory (live + planned) is NOT duplicated here** — the single
source of truth for portal status, paths, backend surfaces, and migrations
is [`docs/portals.md`](./docs/portals.md). At a glance the platform spans:
public site, patient (+ caregiver), doctor, pharmacy, front desk,
billing & finance / TPA claims, lab & pathology, blood bank, nursing + IPD
(ADT/OT), HR & workforce ERP + employee self-service, inventory supply
chain, analytics, admin/operations, and the Aria-Voice command centre.

Cross-cutting: AI features (Aria chatbot, doctor-portal HITL streaming,
patient health-insights pipeline), DPDP-Act-2023-compliant consent
capture, append-only audit logs, hierarchical caregiver "acting-for"
context.

---

## Top-level stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 16.2.12 (App Router, Turbopack) · React 19 · TS 5 · Tailwind 3.4 · TanStack Query 5 · Zustand · MSW · shadcn/ui |
| Backend  | FastAPI ≥ 0.111 · SQLAlchemy 2 async · Alembic · Pydantic 2 · structlog · APScheduler |
| Data     | PostgreSQL 16 (prod) / SQLite (dev) · Redis 7 (optional, in-memory fallback) · Meilisearch v1.7 |
| AI       | Anthropic Claude (doctor-portal HITL) · OpenAI `gpt-5` / `gpt-5-nano` + LangChain + LangGraph (Aria + health insights + analytics) · Sarvam (voice) · BM25 vectorless RAG |
| Auth     | JWT HS256 · mobile OTP (patient) · username+password (staff) · `X-Acting-For` header for caregiver context |
| Compliance | DPDP Act 2023 · IT Act 2000 · audit middleware · consent middleware |

---

## High-level data flow

```
                    Browser (Next.js 16 SSR/CSR)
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
| `frontend/app/(blood-bank)/**` | [`frontend/app/(blood-bank)/CLAUDE.md`](./frontend/app/(blood-bank)/CLAUDE.md) | — |
| `frontend/app/(employee)/**`   | [`frontend/app/(employee)/CLAUDE.md`](./frontend/app/(employee)/CLAUDE.md) | — |
| `frontend/app/(command-centre)/**` | [`frontend/app/(command-centre)/CLAUDE.md`](./frontend/app/(command-centre)/CLAUDE.md) | — |
| `frontend/app/(admin)/hr/**`   | [`frontend/app/(admin)/hr/CLAUDE.md`](./frontend/app/(admin)/hr/CLAUDE.md) | — |
| `frontend/app/(admin)/inventory/**` | [`frontend/app/(admin)/inventory/CLAUDE.md`](./frontend/app/(admin)/inventory/CLAUDE.md) | — |

### Backend
| Working in… | Auto-loaded `CLAUDE.md` | Deep reference |
|---|---|---|
| `backend/**`                   | [`backend/CLAUDE.md`](./backend/CLAUDE.md) | [`backend/ARCHITECTURE.md`](./backend/ARCHITECTURE.md) |
| `backend/app/routers/**`       | [`backend/app/routers/CLAUDE.md`](./backend/app/routers/CLAUDE.md) | — |
| `backend/app/services/**`      | [`backend/app/services/CLAUDE.md`](./backend/app/services/CLAUDE.md) | — |
| `backend/app/models/**`        | [`backend/app/models/CLAUDE.md`](./backend/app/models/CLAUDE.md) | — |
| `voice/**` (Aria-Voice sidecar)| [`voice/CLAUDE.md`](./voice/CLAUDE.md) | [`voice/README.md`](./voice/README.md) |

Cross-cutting mechanics (caregiver context · migrations portability ·
i18n parity · HITL AI) live in path-scoped rules under
[`.claude/rules/`](./.claude/rules/) and load only when matching files
are touched.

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
| AI streaming protocol (SSE event types) | [`docs/domains/ai.md`](./docs/domains/ai.md) + `document-fullstack-codebase` skill refs |
| Aria chatbot (LangGraph + BM25 RAG) | [`backend/ARCHITECTURE.md §7.2`](./backend/ARCHITECTURE.md#72-aria-chatbot-apparia) |
| Patient health-insights pipeline | [`backend/ARCHITECTURE.md §7.3`](./backend/ARCHITECTURE.md#73-patient-health-insights-pipeline-appaihealth_insights) |
| Background jobs + lifespan contract | [`backend/ARCHITECTURE.md §1`](./backend/ARCHITECTURE.md#1-lifespan--startup-contract) and `§8` |
| Caregiver subsystem schema (0009 + 0010) | [`backend/ARCHITECTURE.md §11`](./backend/ARCHITECTURE.md#11-cross-cutting-concerns) + [`docs/database_schema.md §3.2`](./docs/database_schema.md) |
| Caregiver-aware cache keys (frontend) | [`frontend/app/(portal)/CLAUDE.md`](./frontend/app/(portal)/CLAUDE.md) |
| HITL gate pattern | [`frontend/app/(doctor)/CLAUDE.md`](./frontend/app/(doctor)/CLAUDE.md) |
| i18n parity rule | Root [`CLAUDE.md`](./CLAUDE.md) + [`frontend/CLAUDE.md`](./frontend/CLAUDE.md) |
| Public site routes + transformers | [`frontend/app/(public)/CLAUDE.md`](./frontend/app/(public)/CLAUDE.md) |
| Operations dashboard + metrics jitter | [`backend/ARCHITECTURE.md §8`](./backend/ARCHITECTURE.md#8-background-jobs-apptasks) + [`frontend/app/(admin)/CLAUDE.md`](./frontend/app/(admin)/CLAUDE.md) |
| Grievance system | [`backend/ARCHITECTURE.md §4`](./backend/ARCHITECTURE.md#4-routers-mounted-in-mainpy) + [`frontend/app/(admin)/CLAUDE.md`](./frontend/app/(admin)/CLAUDE.md) |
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
- **L4 — `docs/changelog.md`, `docs/archive/`, [`docs/adr/`](./docs/adr/)**
  reference/history. Never auto-load; ADRs explain locked decisions.

Per-file roles:

- **Root `ARCHITECTURE.md`** (this file) — index only. ~1 page.
- **`CLAUDE.md` files** — auto-loaded rules + conventions. Small,
  scoped, ≤ 150 lines each. Anti-patterns are more useful than
  positive rules. Detailed standards live in the
  `document-fullstack-codebase` skill.
- **`<subsystem>/ARCHITECTURE.md`** — deep system maps. Read on demand.
  Re-organise as the subsystem grows.
- **[`docs/README.md`](./docs/README.md)** — index into the modular docs
  set (delivery state, API reference, data models, env, scripts, tests,
  TODOs, changelog — each its own file). `CODE_DOCUMENTATION_REPORT.md`
  at root is a legacy pointer to it.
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

## Adding a new portal

For each planned portal (see the ⬜ rows in [`docs/portals.md`](./docs/portals.md)):

1. Run `/new-portal <name>` (frontend scaffold + `CLAUDE.md`).
2. Run `/add-endpoint <name>` for each backend route surface needed.
3. Update [`docs/portals.md`](./docs/portals.md) (root `CLAUDE.md` no
   longer carries a portal list).
4. Update [`docs/features_delivered.md`](./docs/features_delivered.md) §1.
5. Don't touch this index file unless cross-cutting plumbing changed.

---

*Last refreshed: 2026-07-07 (documentation-architecture refactor, ADR
0008: portal table delegated to `docs/portals.md`; scoped-doc map
completed — blood bank, employee, HR, inventory, command centre, voice;
`.claude/rules/` introduced; docs index moved to `docs/README.md`;
migration head 0076). This file is intentionally short — drift checks
come from re-running `/audit-portal` and `/doc-feature`, not from
re-reading.*

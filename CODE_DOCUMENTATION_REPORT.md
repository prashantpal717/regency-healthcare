# Code Documentation Report — Regency Healthcare

**Last refreshed:** 2026-06-04 (Lab & Pathology L1–L3 live; documentation governance audit — domain indexes, ADRs, compliance doc)
**Companion:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) — system design.
**Layer-2 domain indexes:** [`docs/domains/`](./docs/domains/) — per-domain "who owns what".

To reduce token consumption and improve LLM parsing speed, the monolithic code documentation report has been split into modular files located in the `docs/` directory. Please refer to the specific documents below:

---

## 📂 Documentation Sections

1. 🚀 **[Features & Modules — Delivered to Date](./docs/features_delivered.md)**
   * Overview of all live, planned, and in-progress features across the portals (patient, doctor, operations, pharmacy, nurse).
2. 🔌 **[API Reference](./docs/api_reference.md)**
   * Complete list of endpoints, path parameters, request/response models, auth constraints, and request headers.
3. 🗄️ **[Data Models & Database Schema](./docs/database_schema.md)**
   * Database table structures, SQLAlchemy configurations, and migration approach.
4. ⚙️ **[Configuration & Environment Variables](./docs/config_and_env.md)**
   * Complete reference of backend and frontend `.env` parameters.
5. 📜 **[Scripts & Commands](./docs/scripts_and_commands.md)**
   * Quick-start commands, root Makefile tasks, and bulk database seed/import scripts.
6. 🧪 **[Testing Coverage](./docs/testing_coverage.md)**
   * Test framework, coverage expectations, and known testing gaps.
7. ⚠️ **[Known Issues, TODOs & Technical Debt](./docs/known_issues.md)**
   * Existing `TODO` markers, stubs, implementation drift, and troubleshooting tips.
8. ⏳ **[Delivery Summary / Changelog](./docs/changelog.md)**
   * Milestone-by-milestone change history and delivery changelog.
9. 🔐 **[Compliance](./docs/compliance.md)**
   * DPDP / IT-Act posture as implemented — consent, audit, RBAC, plus explicit gaps.
10. 🧭 **[Domain Indexes](./docs/domains/)**
   * Layer-2 routing tables per domain (patient, doctor, appointment, billing, pharmacy, pathology, EMR, AI, auth, notifications).
11. 🏛️ **[Architecture Decision Records](./docs/adr/)**
   * Immutable records of locked, hard-to-reverse decisions and their rationale.

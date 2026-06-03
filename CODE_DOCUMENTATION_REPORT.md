# Code Documentation Report — Regency Healthcare

**Last refreshed:** 2026-06-03 (Billing & Payments programme E1–E6 + Front Desk)
**Companion:** [`Architecture.md`](./Architecture.md) — system design.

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

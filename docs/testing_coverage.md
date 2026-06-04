## 6. Testing Coverage

### 6.1 Backend
- Framework: `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`).
- Coverage gate: `fail_under = 70` (configured in `pyproject.toml`,
  enforced by `make test`).
- Layout: 17 test modules under `backend/tests/` (full table in
  [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §10).
- Run: `make test` or `pytest -v --cov=app --cov-report=term-missing`.
- Coverage now spans auth · patients · appointments · doctors · aria ·
  operations · health, the **Billing programme**
  (`test_billing_{money,account,portal,ipd,claims}.py`, E1–E6) and the
  **Lab portal** (`test_lab_{portal,results,analyzer,westgard,reference}.py`,
  L1–L3-A).

### 6.2 Frontend
- Jest is wired up (`npm test`) but **no unit-test suite exists yet**.
- Quality bar today: `npm run typecheck` + `npm run lint` + manual
  smoke through each route group.
- MSW handlers (`frontend/mocks/handlers/*.ts`) provide repeatable
  data for manual QA without a live backend.

### 6.3 Known coverage gaps
- Caregiver subsystem (`routers/caregivers.py`, `services/caregiver_service.py`) — no pytest module yet; covered manually via the May 26 httpx smoke test embedded in this report's changelog.
- Health-insights LangGraph pipeline — no pytest module yet.
- Notifications + Pharmacy services — no pytest module yet.
- Lab L3-B/C/E (reagents, outreach, histopath) — no dedicated pytest module yet.
- Frontend — zero unit tests.

---


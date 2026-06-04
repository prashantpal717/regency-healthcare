## 6. Testing Coverage

### 6.1 Backend
- Framework: `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`).
- Coverage gate: `fail_under = 70` (configured in `pyproject.toml`,
  enforced by `make test`).
- Layout: 17 test modules under `backend/tests/` (see [`backend/ARCHITECTURE.md`](../backend/ARCHITECTURE.md) §10).
- Run: `make test` or `pytest -v --cov=app --cov-report=term-missing`.

### 6.2 Frontend
- Jest is wired up (`npm test`) but **no unit-test suite exists yet**.
- Quality bar today: `npm run typecheck` + `npm run lint` + manual
  smoke through each route group.
- MSW handlers (`frontend/mocks/handlers/*.ts`) provide repeatable
  data for manual QA without a live backend.

### 6.3 Known coverage gaps
- Caregiver subsystem (`routers/caregivers.py`, `services/caregiver_service.py`) — no pytest module yet; covered manually via the May 26 httpx smoke test embedded in this report's changelog.
- Health-insights LangGraph pipeline — no pytest module yet.
- Notifications + Billing services — no pytest module yet.
- Frontend — zero unit tests.

---


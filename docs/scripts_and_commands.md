## 5. Scripts & Commands

### 5.1 Root Makefile

| Command | What it does |
|---|---|
| `make dev`     | Copy `.env.example → .env` if missing, then `docker compose up --build` |
| `make seed`    | `docker compose exec backend python seed.py` (idempotent) |
| `make migrate` | `docker compose exec backend alembic upgrade head` |
| `make test`    | `docker compose exec backend pytest -v --tb=short --cov=app --cov-report=term-missing` |
| `make lint`    | Backend (`ruff check . && mypy .`) + frontend (`npm run lint && npm run typecheck`) |
| `make docs-check` | Documentation drift-guard (`scripts/check_docs.py`) — fails on broken relative links, filename case traps (wrong-case `ARCHITECTURE.md` / `CLAUDE.md`), and stale monolith `§NN` anchors. Runs in CI (`docs` job). |
| `make logs`    | `docker compose logs -f backend frontend` |
| `make shell`   | `docker compose exec backend bash` |
| `make build`   | `docker compose build --no-cache` |
| `make clean`   | Stop containers + remove volumes + delete `__pycache__`, `frontend/.next` |

### 5.2 Frontend `package.json`

| Command | What it does |
|---|---|
| `npm run dev`       | Next.js dev server (proxies `/api` to `API_URL`) |
| `npm run dev:mock`  | Same as above but `NEXT_PUBLIC_USE_MSW=true` (MSW handlers serve `/api`) |
| `npm run build`     | Production build (`next build`) |
| `npm run start`     | Production server (`next start`) |
| `npm run lint`      | ESLint CLI over `app components lib` (flat config — `next lint` was removed in Next 16) |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test`          | Jest (`--passWithNoTests` until tests exist) |
| `npm run msw:init`  | One-off: copy MSW service worker to `public/` |

### 5.3 Backend one-off scripts (`backend/scripts/`)

| Script | What it does |
|---|---|
| `import_doctors_csv.py` | Bulk-import doctors from CSV. Idempotent on `registration_number`. Pushes to Postgres + Meili. Run from inside the container: `python scripts/import_doctors_csv.py path/to/file.csv` |
| `seed_shivani_demo.py`  | Idempotent seed for the "Shivani Khanna" reference patient (vitals, meds, appointments, prescriptions, lab reports, invoices). Used in QA + the May 26 hotfix smoke test. |
| `seed_pharmacy.py`      | Idempotent pharmacy MVP seed: 50 drugs across 12 therapeutic classes, 19 known interactions, 450 inventory batches (3 per drug × 3 hospitals), 12 counters. Demo edge cases: Atorvastatin Lipitor = 0 stock at Kanpur, Metformin low batch, Amoxicillin Syrup near-expiry. Called automatically at the end of `seed.py:main()` after hospitals seed. Standalone: `python seed_pharmacy.py` (preserves existing DB). |
| `seed_lab.py`           | Lab & Pathology catalogue seed (L1-A): `test_catalog` (common orderable tests + CBC / Lipid Profile panels with LOINC codes, units, age/sex reference ranges, critical thresholds), `test_panel_items`, and one `lab_worklists` row per department per hospital. Tests link to the billing tariffs seeded by `seed.seed_billing_catalog` so a released result posts a priced `charges.source="lab"` line. Imported + called from `seed.py:main()` **after** the billing catalogue (so tariff lookups resolve). Not standalone — runs via `seed.py`. |

> `seed_pharmacy.py` and `seed_lab.py` live at the **backend root** (not
> `backend/scripts/`); both are orchestrated by `seed.py:main()`.

### 5.4 Local-dev quick-start (no Docker)

```bash
# Backend
cd backend
python -m venv venv && source venv/Scripts/activate   # Windows
pip install -r requirements.txt
alembic upgrade head
python seed.py
uvicorn app.main:app --reload --port 8000

# Frontend (in a separate shell)
cd frontend
npm install
echo "API_URL=http://localhost:8000" > .env.local
npm run dev
```

---


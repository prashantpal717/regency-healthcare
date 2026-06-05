.PHONY: dev seed seed-keep migrate test lint docs-check clean logs build shell

## Start full stack (first run: builds images)
dev:
	@cp -n .env.example .env 2>/dev/null || true
	docker compose up --build

## Run seed script (idempotent — safe to re-run). Refuses if real
## (CSV-imported) doctors exist, to protect them. Use seed-keep instead.
seed:
	docker compose exec backend python seed.py

## Re-seed demo SUPPORT data (patients, staff, slots, appointments) while
## KEEPING the real CSV-imported doctor roster + hospitals untouched.
seed-keep:
	docker compose exec -e REGENCY_SEED_PRESERVE_DOCTORS=1 backend python seed.py

## Run Alembic migrations
migrate:
	docker compose exec backend alembic upgrade head

## Run all backend tests
test:
	docker compose exec backend pytest -v --tb=short --cov=app --cov-report=term-missing

## Lint backend (Ruff + mypy) and frontend (ESLint + tsc)
lint:
	docker compose exec backend ruff check . && mypy .
	cd frontend && npm run lint && npm run typecheck

## Documentation drift-guard — broken links, case traps, stale anchors
docs-check:
	python3 scripts/check_docs.py

## Tail logs for backend + frontend
logs:
	docker compose logs -f backend frontend

## Open a shell inside the backend container
shell:
	docker compose exec backend bash

## Build production images
build:
	docker compose build --no-cache

## Stop and remove all containers + volumes (destroys DB data)
clean:
	docker compose down -v
	find backend -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf frontend/.next

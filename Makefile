.PHONY: dev seed seed-keep migrate test lint docs-check clean logs build shell analytics-mvp voice voice-local voice-tunnel

## Start full stack (first run: builds images)
dev:
	@cp -n .env.example .env 2>/dev/null || true
	docker compose up --build

## Aria-Voice runs LOCALLY on the host (removed from Docker to reclaim ~2.3 GB
## of Pipecat/audio image). Backend/frontend/postgres/redis/meili and the
## whatsapp ngrok tunnel stay in Docker as before. Bring the stack up with
## `make dev`, then start these two in separate terminals:
voice:
	@echo "Aria-Voice now runs on the host, not Docker. In separate terminals:"
	@echo ""
	@echo "  Terminal 1 (sidecar):  make voice-local"
	@echo "  Terminal 2 (tunnel) :  make voice-tunnel"
	@echo ""
	@echo "Prereqs: voice/.venv activated deps installed, SARVAM_API_KEY +"
	@echo "VOICE_INGEST_SECRET in .env, NGROK_AUTHTOKEN_VOICE + NGROK_VOICE_DOMAIN"
	@echo "in .env, and the Docker backend up on :8000 (make dev)."

## Run the Aria-Voice sidecar from the host venv against the running portal.
## --ws-ping-interval / --ws-ping-timeout keep the Exotel leg alive during
## conversational pauses (NAT / tunnel / carrier proxies otherwise idle-close
## the socket, causing the "silent then dropped" call signature) and surface a
## half-open peer within ~30s so the disconnect handler runs instead of the
## call sitting mute.
voice-local:
	cd voice && . .venv/bin/activate && uvicorn server:app --host 0.0.0.0 --port 8001 --reload \
		--ws-ping-interval 20 --ws-ping-timeout 10

## Open the Exotel-facing ngrok tunnel for the local sidecar. Reads the
## authtoken + reserved domain from the root .env (NGROK_AUTHTOKEN_VOICE,
## NGROK_VOICE_DOMAIN) and passes them per-invocation so it does NOT modify
## the host's global ngrok config — that keeps it independent of the still-
## dockerized whatsapp tunnel (which uses a different ngrok account).
voice-tunnel:
	@set -a && . ./.env && set +a && \
		ngrok http --authtoken=$$NGROK_AUTHTOKEN_VOICE --domain=$$NGROK_VOICE_DOMAIN 8001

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

## AI Analytics MVP — 100% local, no cloud (SQLite + synthetic data).
## Migrates the local SQLite DB and seeds synthetic Operations/Billing/HR data
## plus a leadership login, then prints the two run commands. The chatbot runs
## offline (deterministic) with no key; set OPENAI_API_KEY in backend/.env for
## the live LLM path (synthetic data only — the residency guard enforces it).
analytics-mvp:
	cd backend && alembic upgrade head && ANALYTICS_SYNTHETIC_DATA=true python -m scripts.seed_analytics_demo
	@echo ""
	@echo "▶ Backend : cd backend && ANALYTICS_SYNTHETIC_DATA=true uvicorn app.main:app --reload --port 8000"
	@echo "▶ Frontend: cd frontend && npm run dev"
	@echo "▶ Open    : http://localhost:3000/analytics"
	@echo "▶ Login   : leadership@regencyhealth.co.in  /  demo1234"

## Build production images
build:
	docker compose build --no-cache

## Stop and remove all containers + volumes (destroys DB data)
clean:
	docker compose down -v
	find backend -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf frontend/.next

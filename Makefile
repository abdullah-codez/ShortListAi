# Single entry point for every dev command. Targets are implemented in roadmap task M0-T1.
# Keep this file as the contract: CLAUDE.md and docs reference these target names.

.PHONY: dev-setup dev-token setup api worker compiler web lint typecheck test types eval-replica eval-tailor db-up db-migrate

setup:            ## install backend + web deps, pre-fetch Tectonic bundle
	cd backend && uv sync
	cd web && npm install
	cd backend && uv run python -m shortlist.compile.warmup

api:              ## FastAPI with reload
	cd backend && uv run uvicorn shortlist.api.app:app --reload --port 8000

worker:           ## job worker (runs ingest + tailor graphs)
	cd backend && uv run python -m shortlist.worker

compiler:         ## compile worker (Tectonic, sandboxed)
	cd backend && uv run python -m shortlist.compile.worker

web:              ## Vite dev server
	cd web && npm run dev

lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run lint-imports
	cd web && npm run lint

typecheck:
	cd backend && uv run mypy src tests evals
	cd web && npx tsc --noEmit

test:
	cd backend && uv run pytest -q
	cd web && npm test -- --run

types:            ## Pydantic -> JSON Schema -> TypeScript (web/src/api/types.gen.ts)
	cd backend && uv run python -m shortlist.api.export_schema ../web/src/api/schema.json
	cd web && npm run gen:types

eval-replica:     ## replica fidelity over corpus/ (see docs/TESTING.md)
	cd backend && uv run python -m evals.replica --manifest ../corpus/replica/manifest.yaml $(ARGS)

dev-setup:        ## create the local database, apply the auth shim and migrations
	cd backend && uv run python -m shortlist.devsetup

dev-token:        ## print a local sign-in token for the web app (localStorage 'shortlist.token')
	cd backend && uv run python -m shortlist.devtoken

eval-tailor:      ## tailoring evals over corpus/tailoring/ (see docs/TESTING.md)
	cd backend && uv run python -m evals.tailor --cases ../corpus/tailoring $(ARGS)

db-up:
	docker compose -f infra/docker-compose.yml up -d postgres

db-migrate:
	cd backend && uv run python -m shortlist.store.migrate

# MetricTrace — unified development commands
# Usage: make <target>
#
# Requires:
#   Python 3.11+, pip, Node.js 18+, npm
#   pip install -r backend/requirements.txt  (run once)
#   cd frontend && npm install               (run once)

BACKEND_PORT  := 8011
FRONTEND_PORT := 3000
BACKEND_DIR   := backend
FRONTEND_DIR  := frontend

.PHONY: help dev backend frontend migrate check install \
        test test-backend test-frontend build lint \
        docker-up docker-down

# ── Default ─────────────────────────────────────────────────────────────────

help:            ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

# ── Development ─────────────────────────────────────────────────────────────

dev:             ## Start backend (8011) and frontend (3000) together
	@bash dev.sh all

backend:         ## Start backend only on port 8011
	@cd $(BACKEND_DIR) && AUTH_BYPASS=true python -m uvicorn app.main:app \
	  --host 0.0.0.0 --port $(BACKEND_PORT) --log-level info

frontend:        ## Start frontend only on port 3000
	@cd $(FRONTEND_DIR) && npm run dev

migrate:         ## Run Alembic migrations to head
	@cd $(BACKEND_DIR) && python -m alembic -c alembic/alembic.ini upgrade head

check:           ## Verify both services are reachable
	@bash dev.sh check

# ── Installation ─────────────────────────────────────────────────────────────

install:         ## Install all dependencies (Python + Node)
	pip install -r $(BACKEND_DIR)/requirements.txt
	cd $(FRONTEND_DIR) && npm install

install-backend: ## Install Python dependencies only
	pip install -r $(BACKEND_DIR)/requirements.txt

install-frontend:## Install Node dependencies only
	cd $(FRONTEND_DIR) && npm install

# ── Tests ────────────────────────────────────────────────────────────────────

test:            ## Run all tests (backend + frontend type-check)
	$(MAKE) test-backend test-frontend

test-backend:    ## Run backend pytest suite
	cd $(BACKEND_DIR) && python -m pytest -x -q

test-frontend:   ## TypeScript check + production build
	cd $(FRONTEND_DIR) && npx tsc --noEmit && npm run build

# ── Build ────────────────────────────────────────────────────────────────────

build:           ## Build frontend for production
	cd $(FRONTEND_DIR) && npm run build

# ── Lint ─────────────────────────────────────────────────────────────────────

lint:            ## Lint backend (ruff) and frontend (tsc)
	cd $(BACKEND_DIR) && python -m ruff check .
	cd $(FRONTEND_DIR) && npx tsc --noEmit

# ── Docker ───────────────────────────────────────────────────────────────────

docker-up:       ## Start full stack with Docker Compose
	docker compose up --build -d

docker-down:     ## Stop Docker Compose stack
	docker compose down

docker-logs:     ## Tail Docker Compose logs
	docker compose logs -f

#!/usr/bin/env bash
# MetricTrace local development starter (Linux / macOS)
# Starts the FastAPI backend on port 8011 and the Next.js frontend on port 3000
# in separate background processes, tailing both logs to the terminal.
#
# Prerequisites:
#   pip install -r backend/requirements.txt   (run once)
#   cd frontend && npm install                (run once)
#
# Environment:
#   Backend  reads backend/.env          (copy from backend/.env.example)
#   Frontend reads frontend/.env.local   (copy from frontend/.env.local.example)
#
# Usage:
#   ./dev.sh             — start both services (Ctrl-C to stop both)
#   ./dev.sh backend     — start backend only
#   ./dev.sh frontend    — start frontend only
#   ./dev.sh migrate     — run database migrations only
#   ./dev.sh check       — verify both services are reachable

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"

BACKEND_PORT=8011
FRONTEND_PORT=3000

_wait_for() {
  local url="$1" label="$2" retries=20
  echo "  Waiting for $label…"
  for i in $(seq 1 $retries); do
    if curl -sf "$url" -o /dev/null 2>/dev/null; then
      echo "  ✓ $label is up"
      return 0
    fi
    sleep 1
  done
  echo "  ✗ $label did not become available after ${retries}s" >&2
  return 1
}

cmd="${1:-all}"

case "$cmd" in

  migrate)
    echo "[MetricTrace] Running database migrations…"
    cd "$BACKEND"
    python -m alembic -c alembic/alembic.ini upgrade head
    echo "[MetricTrace] Migrations complete."
    ;;

  backend)
    echo "[MetricTrace] Starting backend on http://127.0.0.1:$BACKEND_PORT"
    cd "$BACKEND"
    AUTH_BYPASS=true python -m uvicorn app.main:app \
      --host 0.0.0.0 --port "$BACKEND_PORT" --log-level info
    ;;

  frontend)
    echo "[MetricTrace] Starting frontend on http://localhost:$FRONTEND_PORT"
    cd "$FRONTEND"
    npm run dev
    ;;

  check)
    echo "[MetricTrace] Checking services…"
    curl -sf "http://127.0.0.1:$BACKEND_PORT/health" | python3 -m json.tool || echo "  Backend: not reachable"
    curl -sf "http://127.0.0.1:$BACKEND_PORT/api/v1/version" | python3 -m json.tool || echo "  Version endpoint: not reachable"
    curl -sf -o /dev/null -w "  Frontend HTTP: %{http_code}\n" "http://localhost:$FRONTEND_PORT/"
    ;;

  all|*)
    echo "[MetricTrace] Starting backend + frontend…"
    echo "  Backend  → http://127.0.0.1:$BACKEND_PORT"
    echo "  Frontend → http://localhost:$FRONTEND_PORT"
    echo "  Press Ctrl-C to stop both."
    echo ""

    # Start backend in background, capture PID
    (
      cd "$BACKEND"
      AUTH_BYPASS=true python -m uvicorn app.main:app \
        --host 0.0.0.0 --port "$BACKEND_PORT" --log-level info
    ) &
    BACKEND_PID=$!

    # Give the backend a moment to initialise before starting the frontend
    _wait_for "http://127.0.0.1:$BACKEND_PORT/health" "backend" || true

    # Start frontend in background
    (
      cd "$FRONTEND"
      npm run dev
    ) &
    FRONTEND_PID=$!

    # Trap Ctrl-C to kill both processes cleanly
    trap 'echo ""; echo "[MetricTrace] Stopping…"; kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null; wait; echo "[MetricTrace] Stopped."' INT TERM

    wait "$BACKEND_PID" "$FRONTEND_PID"
    ;;
esac

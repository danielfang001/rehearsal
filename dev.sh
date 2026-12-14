#!/usr/bin/env bash
# Start the backend (port 8000) and the web app (port 5173). Ctrl+C stops both.
# Offline mode without Claude: REHEARSAL_MOCK=1 ./dev.sh
set -e
cd "$(dirname "$0")"
(cd backend && uv run uvicorn rehearsal.server:app --port 8000 --reload) &
BACK=$!
trap 'kill $BACK 2>/dev/null' EXIT
cd web && npx vite --port 5173 --open

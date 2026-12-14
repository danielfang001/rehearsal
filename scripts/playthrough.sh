#!/usr/bin/env bash
# Play through the app in a headless browser and save screenshots. See docs/PLAYTHROUGH.md.
#
# It runs its own copy of the app: an offline backend on port 8100 with an empty, temporary save folder,
# and a web server on port 5174. Your own servers, saves and scenarios are never touched, so you can keep
# playing while it runs.
#
#   scripts/playthrough.sh                 # screenshots go to playthrough/ (git ignores it)
#   scripts/playthrough.sh some/folder     # or somewhere else
set -e
cd "$(dirname "$0")/.."
OUT="$(cd "$(dirname "${1:-playthrough}")" && pwd)/$(basename "${1:-playthrough}")"
mkdir -p "$OUT"
DATA="$(mktemp -d)"
cleanup() { kill $BACK $WEB 2>/dev/null; rm -rf "$DATA"; }
trap cleanup EXIT

(cd backend && REHEARSAL_BACKEND=mock REHEARSAL_PORT=8100 REHEARSAL_SESSIONS="$DATA/sessions" REHEARSAL_MINE="$DATA/mine" REHEARSAL_CHARACTERS="$DATA/characters" \
  exec uv run uvicorn rehearsal.server:app --port 8100 --log-level warning) &
BACK=$!
(cd web && REHEARSAL_API=http://localhost:8100 exec npx vite --port 5174 --strictPort --bypass-lock --logLevel warn) &
WEB=$!

for i in $(seq 60); do
  curl -sf localhost:8100/api/scenarios >/dev/null && curl -sf localhost:5174/ >/dev/null && break
  sleep 0.5
done

cd web && node scripts/playthrough.mjs http://localhost:5174 "$OUT"

#!/usr/bin/env bash
# The replay page: its server on port 8200. Open http://localhost:5173/replay (the game's ./dev.sh serves the page).
cd "$(dirname "$0")/../../backend" && exec uv run uvicorn server:app --app-dir ../eval/replay --port 8200 --reload --reload-dir ../eval/replay

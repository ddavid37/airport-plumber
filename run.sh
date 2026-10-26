#!/usr/bin/env bash
# One command: install if needed, then run the API (:8000) and the web app (:3000).
set -euo pipefail
cd "$(dirname "$0")"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r backend/requirements.txt
[ -f .env ] || { cp .env.example .env; echo "Created .env: add your OPENROUTER_API_KEY"; }
[ -f data/airports.json ] || .venv/bin/python -m backend.pipeline.build --all-hubs
[ -d frontend/node_modules ] || (cd frontend && npm install)

.venv/bin/uvicorn backend.api:app --port 8000 --reload --reload-dir backend &
API_PID=$!
trap 'kill $API_PID 2>/dev/null' EXIT
cd frontend && npm run dev

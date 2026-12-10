#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
(cd backend && pip install -r requirements.txt && uvicorn app.main:app --port 8000) &
(cd frontend && npm install && npm run dev) &
wait

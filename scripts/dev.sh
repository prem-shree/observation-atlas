#!/usr/bin/env bash
# Restart the API and worker on the host for development. Logs go to $LOG_DIR (default .dev).
set -euo pipefail
cd "$(dirname "$0")/.."
LOG_DIR=${LOG_DIR:-.dev}; mkdir -p "$LOG_DIR"
export ADMIN_TOKEN=${ADMIN_TOKEN:-dev-admin-token-0123456789abcdef}
start() { # name, command...
  local pid="$LOG_DIR/$1.pid"
  if [ -f "$pid" ] && kill -0 "$(cat "$pid")" 2>/dev/null; then kill "$(cat "$pid")"; sleep 1; fi
  nohup "${@:2}" >"$LOG_DIR/$1.log" 2>&1 & echo $! >"$pid"
}
.venv/bin/python -m atlas_core.migrate
start api .venv/bin/uvicorn atlas_api.main:app --port 8000 --no-access-log
start worker .venv/bin/python -m atlas_ingest

#!/usr/bin/env bash
# MatchDay - launch the mission-control web UI.
#
#   ./run.sh            # offline demo on http://localhost:8042 (no keys needed)
#   ./run.sh 9000       # custom port
#
# For the live Gemini + MongoDB MCP path, see docs/DEPLOY.md and set MATCHDAY_MODE=live.
set -euo pipefail
cd "$(dirname "$0")"
set -a; [ -f .env ] && . ./.env; set +a   # load keys / MATCHDAY_MODE from .env if present
PORT="${1:-8042}"
PY="${PYTHON:-python3}"
echo "MatchDay -> http://localhost:${PORT}  (mode: ${MATCHDAY_MODE:-offline})"
exec "$PY" -m matchday.cli serve --port "$PORT"

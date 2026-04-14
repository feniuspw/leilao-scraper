#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT_DIR/logs"
mkdir -p "$LOG_DIR"

cd "$ROOT_DIR"
if [[ ! -f "$ROOT_DIR/.venv/bin/activate" ]]; then
  echo "missing virtualenv at $ROOT_DIR/.venv; create it before running this script" >&2
  exit 1
fi
source "$ROOT_DIR/.venv/bin/activate"
FLOW_ID=$(uuidgen)
export LOG_FLOW=front_pages
export LOG_FLOW_ID="$FLOW_ID"
export LOG_FORMAT=json

timestamp() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

echo "[$(timestamp)] [front_pages:$FLOW_ID] pipeline start"
python3 -m app.cli queue-front-pages --all --max-pages 4
python3 -m app.cli route-worker
python3 -m app.cli update-worker
python3 -m app.cli detail-worker
python3 -m app.cli persist-worker
echo "[$(timestamp)] [front_pages:$FLOW_ID] pipeline finish"

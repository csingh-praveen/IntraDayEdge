#!/usr/bin/env bash
# IntraDay Edge launcher (macOS Intel/Apple Silicon, Linux). Starts the engine and the web UI
# as separate processes, keeps the Mac awake with caffeinate while the engine runs, opens the UI.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${EDGE_PORT:-8765}"

# pick the newest Python 3.11+ available
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "✗ Python 3.11 or newer is required. Install it from https://www.python.org/downloads/macos/ or run: brew install python@3.12"
  exit 1
fi

# create / refresh the virtual environment when requirements change
STAMP=.venv/.requirements.sha
REQ_SHA=$(shasum requirements.txt 2>/dev/null | cut -d' ' -f1 || sha1sum requirements.txt | cut -d' ' -f1)
if [ ! -x .venv/bin/python ] || [ "$(cat "$STAMP" 2>/dev/null)" != "$REQ_SHA" ]; then
  echo "→ Setting up Python environment with $($PY --version) (first run takes about a minute)…"
  "$PY" -m venv .venv
  ./.venv/bin/python -m pip install --upgrade pip >/dev/null
  ./.venv/bin/python -m pip install -r requirements.txt
  echo "$REQ_SHA" > "$STAMP"
fi
source .venv/bin/activate
mkdir -p data logs

if lsof -i ":$PORT" >/dev/null 2>&1; then
  echo "✗ Port $PORT is already in use (is IntraDay Edge already running?). Set EDGE_PORT to use another port."
  exit 1
fi

command -v caffeinate >/dev/null 2>&1 && export EDGE_CAFFEINATED=1
echo "→ Starting engine…"
python -m edge.engine > logs/engine.log 2>&1 &
ENGINE_PID=$!
if [ "${EDGE_CAFFEINATED:-0}" = "1" ]; then
  caffeinate -dimsu -w "$ENGINE_PID" &
  echo "→ caffeinate is keeping this Mac awake while the engine runs"
fi

cleanup() { echo; echo "→ Stopping engine"; kill "$ENGINE_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

( sleep 3; command -v open >/dev/null && open "http://localhost:$PORT" ) &
echo "→ IntraDay Edge is running at http://localhost:$PORT   (press Ctrl+C or close this window to stop)"
uvicorn server.app:app --host 127.0.0.1 --port "$PORT" --log-level warning

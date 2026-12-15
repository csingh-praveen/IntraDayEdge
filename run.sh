#!/usr/bin/env bash
# IntraDay Edge launcher (macOS Intel/Apple Silicon, Linux). Starts the engine and the web UI
# as separate processes, keeps the Mac awake with caffeinate while the engine runs, opens the UI.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${EDGE_PORT:-8765}"

# pick the newest Python 3.11+ available (Homebrew / python.org first, then PATH)
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in /usr/local/bin/python3.14 /usr/local/bin/python3.13 /usr/local/bin/python3.12 /usr/local/bin/python3.11 \
           /opt/homebrew/bin/python3.14 /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 \
           python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "✗ Python 3.11 or newer is required. Install it from https://www.python.org/downloads/macos/ or run: brew install python@3.12"
  exit 1
fi

# Keep the Python environment, database and logs OUT of cloud-synced folders (Google Drive,
# iCloud, Dropbox): syncing thousands of venv files is slow and a synced SQLite file can corrupt.
case "$PWD" in
  *CloudStorage*|*"Google Drive"*|*"My Drive"*|*"Mobile Documents"*|*Dropbox*|*OneDrive*)
    DEFAULT_HOME="$HOME/Library/Application Support/IntraDayEdge" ;;
  *) DEFAULT_HOME="$PWD" ;;
esac
export EDGE_HOME="${EDGE_HOME:-$DEFAULT_HOME}"
VENV="${EDGE_VENV:-$EDGE_HOME/.venv}"
export EDGE_DB="${EDGE_DB:-$EDGE_HOME/data/edge.db}"
LOGS="$EDGE_HOME/logs"
mkdir -p "$EDGE_HOME" "$(dirname "$EDGE_DB")" "$LOGS"
[ "$DEFAULT_HOME" != "$PWD" ] && echo "→ Cloud-synced folder detected: environment, database and logs live in $EDGE_HOME"

# create / refresh the virtual environment when requirements change
STAMP="$VENV/.requirements.sha"
REQ_SHA=$(shasum requirements.txt 2>/dev/null | cut -d' ' -f1 || sha1sum requirements.txt | cut -d' ' -f1)
if [ ! -x "$VENV/bin/python" ] || [ "$(cat "$STAMP" 2>/dev/null)" != "$REQ_SHA" ]; then
  echo "→ Setting up Python environment with $($PY --version) (first run takes about a minute)…"
  "$PY" -m venv "$VENV"
  "$VENV/bin/python" -m pip install --upgrade pip >/dev/null
  "$VENV/bin/python" -m pip install -r requirements.txt
  echo "$REQ_SHA" > "$STAMP"
fi
source "$VENV/bin/activate"

RUN="$EDGE_HOME/run"
mkdir -p "$RUN"
if lsof -i ":$PORT" >/dev/null 2>&1; then
  if curl -fs "http://127.0.0.1:$PORT/api/state" >/dev/null 2>&1; then
    echo "→ IntraDay Edge is already running at http://localhost:$PORT  (to stop it: double-click \"Stop IntraDay Edge.command\", or Quit in the app)"
    command -v open >/dev/null && open "http://localhost:$PORT"
    exit 0
  fi
  echo "✗ Port $PORT is used by another program. Set EDGE_PORT to use another port."
  exit 1
fi

command -v caffeinate >/dev/null 2>&1 && export EDGE_CAFFEINATED=1
echo "→ Starting engine…"
echo "=== engine start $(date) ===" >> "$LOGS/engine.log"
python -u -m edge.engine >> "$LOGS/engine.log" 2>&1 &
ENGINE_PID=$!
echo "$ENGINE_PID" > "$RUN/engine.pid"
if [ "${EDGE_CAFFEINATED:-0}" = "1" ]; then
  caffeinate -dimsu -w "$ENGINE_PID" &
  echo "→ caffeinate is keeping this Mac awake while the engine runs"
fi

uvicorn server.app:app --host 127.0.0.1 --port "$PORT" --log-level warning >> "$LOGS/server.log" 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" > "$RUN/server.pid"

STOPPING=0
cleanup() {
  [ "$STOPPING" = "1" ] && return
  STOPPING=1
  echo; echo "→ Stopping IntraDay Edge…"
  kill "$SERVER_PID" "$ENGINE_PID" 2>/dev/null || true
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    kill -0 "$ENGINE_PID" 2>/dev/null || kill -0 "$SERVER_PID" 2>/dev/null || break
    sleep 0.5
  done
  kill -9 "$SERVER_PID" "$ENGINE_PID" 2>/dev/null || true
  rm -f "$RUN/engine.pid" "$RUN/server.pid"
  echo "→ Stopped."
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP

( sleep 3; command -v open >/dev/null && open "http://localhost:$PORT" ) &
echo "→ IntraDay Edge is running at http://localhost:$PORT"
echo "  To stop: press Ctrl+C here, close this window, click Quit in the app, or double-click \"Stop IntraDay Edge.command\"."
# return as soon as either process ends (Quit in the app, a crash, or stop.sh)
while kill -0 "$ENGINE_PID" 2>/dev/null && kill -0 "$SERVER_PID" 2>/dev/null; do sleep 1; done

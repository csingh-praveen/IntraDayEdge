#!/usr/bin/env bash
# Stops IntraDay Edge (engine + web UI), however it was started.
cd "$(dirname "$0")"
case "$PWD" in
  *CloudStorage*|*"Google Drive"*|*"My Drive"*|*"Mobile Documents"*|*Dropbox*|*OneDrive*)
    DEFAULT_HOME="$HOME/Library/Application Support/IntraDayEdge" ;;
  *) DEFAULT_HOME="$PWD" ;;
esac
EDGE_HOME="${EDGE_HOME:-$DEFAULT_HOME}"
RUN="$EDGE_HOME/run"
PIDS=""
for f in "$RUN/server.pid" "$RUN/engine.pid"; do
  [ -f "$f" ] && PIDS="$PIDS $(cat "$f")"
done
# also catch copies started some other way (e.g. by hand), only this user's
PIDS="$PIDS $(pgrep -u "$(id -u)" -f 'uvicorn server.app:app' 2>/dev/null) $(pgrep -u "$(id -u)" -f '[Pp]ython[0-9.]* -m edge[.]engine' 2>/dev/null)"
PIDS=$(echo $PIDS | tr ' ' '\n' | sort -u | grep -E '^[0-9]+$' || true)
if [ -z "$PIDS" ]; then
  echo "IntraDay Edge is not running."
  rm -f "$RUN/engine.pid" "$RUN/server.pid"
  exit 0
fi
echo "→ Stopping IntraDay Edge (pids: $(echo $PIDS))…"
kill $PIDS 2>/dev/null || true
for _ in $(seq 1 20); do
  ALIVE=""
  for p in $PIDS; do kill -0 "$p" 2>/dev/null && ALIVE="$ALIVE $p"; done
  [ -z "$ALIVE" ] && break
  sleep 0.5
done
[ -n "${ALIVE:-}" ] && kill -9 $ALIVE 2>/dev/null || true
rm -f "$RUN/engine.pid" "$RUN/server.pid"
echo "→ Stopped. Start it again with \"Start IntraDay Edge.command\"."

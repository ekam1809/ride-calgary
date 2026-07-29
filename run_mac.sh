#!/usr/bin/env bash
# One-command setup + run for macOS (also works on Linux).
#
#   bash ~/dev/ride-calgary/run_mac.sh
#
# First run: downloads Calgary's street network (~2-6 min), builds the
# routing graph (~1-2 min) and the web app (~1 min). Later runs start in seconds.
# Stop the app with Ctrl+C.
#
#   bash ~/dev/ride-calgary/run_mac.sh phone   # also reachable from your iPhone on the same Wi-Fi
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

say() { printf "\n\033[1;32m==> %s\033[0m\n" "$*"; }
die() { printf "\n\033[1;31mERROR: %s\033[0m\n" "$*" >&2; exit 1; }

command -v python3 >/dev/null || die "python3 not found. Install it from https://www.python.org/downloads/"
command -v node >/dev/null && command -v npm >/dev/null || die "Node.js not found. Install the LTS version from https://nodejs.org then re-run."
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -ge 20 ] || die "Node.js $NODE_MAJOR is too old (need 20+). Install the LTS version from https://nodejs.org"

# Optional settings (Google key etc.)
if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; fi

# 1. Street network
GRAPH="$ROOT/backend/data/calgary.graph.json.gz"
if [ ! -f "$GRAPH" ]; then
  if [ ! -f "$ROOT/backend/data/calgary.osm" ]; then
    say "Downloading Calgary's streets and pathways from OpenStreetMap"
    bash "$ROOT/backend/scripts/fetch_osm.sh"
  fi
  say "Building the routing graph"
  (cd "$ROOT/backend" && python3 scripts/build_graph.py data/calgary.osm data/calgary.graph.json.gz)
fi

# 2. Web app
STALE=""
if [ -f "$ROOT/frontend/dist/index.html" ]; then
  STALE="$(find "$ROOT/frontend/src" "$ROOT/frontend/index.html" "$ROOT/frontend/public" -newer "$ROOT/frontend/dist/index.html" -type f 2>/dev/null | head -1)"
fi
if [ ! -f "$ROOT/frontend/dist/index.html" ] || [ -n "$STALE" ]; then
  say "Installing and building the map interface"
  (cd "$ROOT/frontend" && npm install --no-audit --no-fund && npx vite build)
  (cd "$ROOT/frontend" && npx tsc --noEmit >/dev/null 2>&1 && echo "Type check: OK") || echo "(type check reported issues; the app still runs)"
fi

# 3. Run
PORT="${PORT:-8000}"
HOST="127.0.0.1"
if [ "${1:-}" = "phone" ]; then
  HOST="0.0.0.0"
  IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}')"
  say "Phone mode: on your iPhone (same Wi-Fi), open  http://${IP:-<your-mac-ip>}:$PORT"
  echo "If macOS asks whether to accept incoming connections for Python, click Allow."
  echo "On the iPhone: Safari > Share > Add to Home Screen, to get the Ride YYC app icon."
fi
say "Ride Calgary is starting at http://127.0.0.1:$PORT  (Ctrl+C to stop)"
if [ -z "${GOOGLE_MAPS_API_KEY:-}" ]; then
  echo "No GOOGLE_MAPS_API_KEY set: comparisons use a MOCK route. Add your key to $ROOT/.env"
fi
( sleep 2; command -v open >/dev/null && open "http://127.0.0.1:$PORT" ) &
cd "$ROOT/backend"
export RIDE_GRAPH="$GRAPH"
exec python3 -m app.devserver --host "$HOST" --port "$PORT"

#!/bin/bash
# Starts Ride Calgary and gives it a public https link (via localhost.run) for your phone.
# Close this Terminal window to stop everything.
ROOT="$(cd "$(dirname "$0")" && pwd)"
LINK="$ROOT/phone-link.txt"
echo "starting" > "$LINK"
: > "$ROOT/tunnel.log"

caffeinate -dimsu -w $$ &                       # keep the Mac awake while this runs
PORT=8000
if ! curl -s "http://127.0.0.1:$PORT/api/health" >/dev/null; then
  bash "$ROOT/run_mac.sh" > "$ROOT/server.log" 2>&1 &
  SERVER=$!
  trap 'kill $SERVER 2>/dev/null' EXIT
fi
echo "Waiting for the app to start (first run can take a few minutes)..."
for i in $(seq 1 900); do curl -s "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 1; done
curl -s "http://127.0.0.1:$PORT/api/health" >/dev/null || { echo "server failed: see server.log"; echo "server failed" > "$LINK"; exit 1; }
echo "App is running. Opening tunnel..."

while true; do
  ssh -T -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes \
      -R 80:127.0.0.1:$PORT nokey@localhost.run 2>&1 \
    | tee -a "$ROOT/tunnel.log" \
    | grep --line-buffered -Eo 'https://[A-Za-z0-9.-]+\.(lhr\.life|localhost\.run)' \
    | while read -r url; do echo "$url" > "$LINK"; printf "\n\n  PHONE LINK:  %s\n\n" "$url"; done
  echo "tunnel dropped, reconnecting in 5 s..." | tee -a "$ROOT/tunnel.log"
  echo "reconnecting" > "$LINK"
  sleep 5
done

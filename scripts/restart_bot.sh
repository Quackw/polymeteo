#!/usr/bin/env bash
set -euo pipefail

PATTERN='polymeteo_unified.py'
TIMEOUT_SECONDS=5

find_bot_pids() {
  pgrep -f "$PATTERN" | grep -v "^$$$" || true
}

pids="$(find_bot_pids)"

if [[ -z "$pids" ]]; then
  echo "No running bot process found."
  echo "Bot process terminated. Ready for restart."
  exit 0
fi

echo "Found bot process PID(s): $pids"

for pid in $pids; do
  echo "Sending TERM to PID $pid..."
  kill -TERM "$pid" 2>/dev/null || true
done

deadline=$((SECONDS + TIMEOUT_SECONDS))
while [[ $SECONDS -lt $deadline ]]; do
  remaining="$(find_bot_pids)"
  if [[ -z "$remaining" ]]; then
    echo "Bot process terminated. Ready for restart."
    exit 0
  fi
  sleep 1
done

remaining="$(find_bot_pids)"
if [[ -n "$remaining" ]]; then
  echo "Graceful shutdown timed out; force killing PID(s): $remaining"
  for pid in $remaining; do
    kill -9 "$pid" 2>/dev/null || true
  done
fi

echo "Bot process terminated. Ready for restart."

#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p logs runtime
if [[ -f runtime/telegram_outbound_disabled ]]; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') run_polymeteo_unified_disabled_by_runtime_kill_switch" >> logs/bot_manual.log
  exit 0
fi
export POLYMETEO_ENABLE_TELEGRAM_LISTENER="${POLYMETEO_ENABLE_TELEGRAM_LISTENER:-0}"
export POLYMETEO_TELEGRAM_OUTBOUND_ENABLED="${POLYMETEO_TELEGRAM_OUTBOUND_ENABLED:-0}"
export POLYMETEO_TELEGRAM_MUTE="${POLYMETEO_TELEGRAM_MUTE:-1}"
exec python3 -u polymeteo_unified.py >> logs/bot_manual.log 2>&1

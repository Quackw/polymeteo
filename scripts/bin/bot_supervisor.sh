#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
CHECK_INTERVAL=120
SUPERVISOR_LOG="${POLYMETEO_LOG_DIR:-$REPO_ROOT/logs}/bot_supervisor.log"

mkdir -p "${POLYMETEO_LOG_DIR:-$REPO_ROOT/logs}" "${POLYMETEO_RUNTIME_DIR:-$REPO_ROOT/runtime}"

echo "🤖 Bot Supervisor запущен" | tee -a "$SUPERVISOR_LOG"
echo "   Интервал проверки: $CHECK_INTERVAL сек" | tee -a "$SUPERVISOR_LOG"
echo "" | tee -a "$SUPERVISOR_LOG"

while true; do
    NOW_TIME="$(date '+%Y-%m-%d %H:%M:%S')"
    if bash "$SCRIPT_DIR/check_health.sh" >/tmp/polymeteo_check_health.out 2>&1; then
        echo "[$NOW_TIME] ✅ Бот живой" | tee -a "$SUPERVISOR_LOG"
    else
        echo "[$NOW_TIME] ⚠️ Бот требует перезапуска" | tee -a "$SUPERVISOR_LOG"
        cat /tmp/polymeteo_check_health.out | tee -a "$SUPERVISOR_LOG"
        bash "$SCRIPT_DIR/restart_bot.sh" | tee -a "$SUPERVISOR_LOG"
    fi
    sleep "$CHECK_INTERVAL"
done

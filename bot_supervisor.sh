#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CHECK_INTERVAL=120
SUPERVISOR_LOG="$SCRIPT_DIR/logs/bot_supervisor.log"

mkdir -p "$SCRIPT_DIR/logs" "$SCRIPT_DIR/runtime"

echo "🤖 Bot Supervisor запущен" | tee -a "$SUPERVISOR_LOG"
echo "   Интервал проверки: $CHECK_INTERVAL сек" | tee -a "$SUPERVISOR_LOG"
echo "" | tee -a "$SUPERVISOR_LOG"

while true; do
    NOW_TIME="$(date '+%Y-%m-%d %H:%M:%S')"
    if "$SCRIPT_DIR/check_health.sh" >/tmp/polymeteo_check_health.out 2>&1; then
        echo "[$NOW_TIME] ✅ Бот живой" | tee -a "$SUPERVISOR_LOG"
    else
        echo "[$NOW_TIME] ⚠️ Бот требует перезапуска" | tee -a "$SUPERVISOR_LOG"
        cat /tmp/polymeteo_check_health.out | tee -a "$SUPERVISOR_LOG"
        "$SCRIPT_DIR/restart_bot.sh" | tee -a "$SUPERVISOR_LOG"
    fi
    sleep "$CHECK_INTERVAL"
done

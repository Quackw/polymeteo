#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════════════
# Auto-Restart Bot - Простой скрипт для перезагрузки если упал
# ═══════════════════════════════════════════════════════════════════════════════

BOT_DIR="$(cd "$(dirname "$0")" && pwd)"
BOT_SCRIPT="$BOT_DIR/polymeteo_unified.py"
BOT_LOG="$BOT_DIR/logs/bot_restart.log"
CHECK_INTERVAL=120  # 2 минуты

mkdir -p "$BOT_DIR/logs"

echo "🚀 Auto-Restart мониторинг запущен" | tee -a "$BOT_LOG"
echo "   Проверка каждые $CHECK_INTERVAL сек" | tee -a "$BOT_LOG"

while true; do
    BOT_PID=$(pgrep -f "polymeteo_unified.py" | head -1)
    NOW=$(date "+%Y-%m-%d %H:%M:%S")

    if [ -z "$BOT_PID" ]; then
        echo "[$NOW] ❌ Бот УПАЛ! Перезапускаю..." | tee -a "$BOT_LOG"
        cd "$BOT_DIR"
        python3 polymeteo_unified.py > "$BOT_DIR/logs/bot_stdout.log" 2>&1 &
        NEW_PID=$!
        echo "[$NOW] ✅ Бот перезапущен (PID: $NEW_PID)" | tee -a "$BOT_LOG"
    else
        echo "[$NOW] ✅ Бот живой (PID: $BOT_PID)" | tee -a "$BOT_LOG"
    fi

    sleep $CHECK_INTERVAL
done

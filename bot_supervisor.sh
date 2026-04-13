#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════════════
# Bot Supervisor - Проверяет здоровье бота и перезапускает если упал
# ═══════════════════════════════════════════════════════════════════════════════

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BOT_SCRIPT="$SCRIPT_DIR/polymeteo_unified.py"
BOT_LOG="$SCRIPT_DIR/logs/bot_supervisor_stdout.log"
HEALTHCHECK_FILE="$SCRIPT_DIR/runtime/polymeteo_healthcheck.txt"
CHECK_INTERVAL=120  # Проверяем каждые 2 минуты

mkdir -p "$SCRIPT_DIR/logs" "$SCRIPT_DIR/runtime"

echo "🤖 Bot Supervisor запущен"
echo "   Скрипт: $BOT_SCRIPT"
echo "   Healthcheck: $HEALTHCHECK_FILE"
echo "   Интервал проверки: $CHECK_INTERVAL сек"
echo ""

while true; do
    # Проверяем процесс
    BOT_PID=$(pgrep -f "polymeteo_unified.py" | head -1)

    # Проверяем healthcheck файл
    HEALTHCHECK_OK=false
    if [ -f "$HEALTHCHECK_FILE" ]; then
        LAST_UPDATE=$(head -1 "$HEALTHCHECK_FILE")
        LAST_TIME=$(date -f "%Y-%m-%dT%H:%M:%S" -u -j "$LAST_UPDATE" "+%s" 2>/dev/null || echo 0)
        NOW=$(date +%s)
        AGE=$((NOW - LAST_TIME))

        # Если healthcheck обновлялся в последние 5 минут (300 сек), бот живой
        if [ $AGE -lt 300 ]; then
            HEALTHCHECK_OK=true
        fi
    fi

    NOW_TIME=$(date "+%Y-%m-%d %H:%M:%S")

    if [ -z "$BOT_PID" ] || [ "$HEALTHCHECK_OK" = false ]; then
        echo "[$NOW_TIME] ❌ Бот МЁРТВ (PID: $BOT_PID, Healthcheck: $HEALTHCHECK_OK)"
        echo "[$NOW_TIME] 🔄 Перезапускаю бота..."

        # Убиваем старый процесс если есть
        if [ ! -z "$BOT_PID" ]; then
            kill $BOT_PID 2>/dev/null
            sleep 2
        fi

        # Запускаем новый
        cd "$SCRIPT_DIR"
        python3 polymeteo_unified.py > "$BOT_LOG" 2>&1 &
        NEW_PID=$!
        echo "[$NOW_TIME] ✅ Бот перезапущен (PID: $NEW_PID)"
        echo "[$NOW_TIME] 📝 Логи: $BOT_LOG"
        echo ""
    else
        echo "[$NOW_TIME] ✅ Бот живой (PID: $BOT_PID)"
    fi

    sleep $CHECK_INTERVAL
done

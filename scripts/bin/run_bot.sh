#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
FOREGROUND_RUNNER="$REPO_ROOT/scripts/polymeteo_run_foreground.sh"
LOG_DIR="${POLYMETEO_LOG_DIR:-$REPO_ROOT/logs}"
RUNTIME_DIR="${POLYMETEO_RUNTIME_DIR:-$REPO_ROOT/runtime}"
LOG_FILE="$LOG_DIR/bot_manual.log"
PID_FILE="$RUNTIME_DIR/polymeteo.pid"
LOCK_FILE="$RUNTIME_DIR/polymeteo.lock"
HEALTHCHECK_FILE="$RUNTIME_DIR/polymeteo_healthcheck.txt"

mkdir -p "$LOG_DIR" "$RUNTIME_DIR"

read_health_pid() {
    [ -f "$HEALTHCHECK_FILE" ] || return 0
    awk -F= '/^pid=/{print $2; exit}' "$HEALTHCHECK_FILE"
}

if [ -f "$PID_FILE" ]; then
    EXISTING_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "${EXISTING_PID}" ] && kill -0 "$EXISTING_PID" 2>/dev/null; then
        echo "Бот уже запущен (PID: $EXISTING_PID)"
        exit 0
    fi
    rm -f "$PID_FILE"
fi

echo "Запускаю бота..."
cd "$REPO_ROOT"
rm -f "$PID_FILE" "$LOCK_FILE" "$HEALTHCHECK_FILE"
nohup "$FOREGROUND_RUNNER" >> "$LOG_FILE" 2>&1 < /dev/null &
NEW_PID=$!

for _ in $(seq 1 20); do
    if ! kill -0 "$NEW_PID" 2>/dev/null; then
        echo "Не удалось удержать процесс после запуска. Проверь лог: $LOG_FILE"
        rm -f "$PID_FILE" "$LOCK_FILE"
        exit 1
    fi

    HEALTH_PID="$(read_health_pid || true)"
    if [ "$HEALTH_PID" = "$NEW_PID" ]; then
        echo "Бот запущен (PID: $NEW_PID)"
        echo "Лог: $LOG_FILE"
        exit 0
    fi

    sleep 1
done

echo "Процесс запущен, но не дождались свежего healthcheck от нового PID. Проверь лог: $LOG_FILE"
kill "$NEW_PID" 2>/dev/null || true
sleep 1
if kill -0 "$NEW_PID" 2>/dev/null; then
    kill -9 "$NEW_PID" 2>/dev/null || true
fi
rm -f "$PID_FILE" "$LOCK_FILE" "$HEALTHCHECK_FILE"
exit 1

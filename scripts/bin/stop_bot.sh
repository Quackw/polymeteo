#!/bin/bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PID_FILE="$REPO_ROOT/runtime/polymeteo.pid"
LOCK_FILE="$REPO_ROOT/runtime/polymeteo.lock"
HEALTHCHECK_FILE="$REPO_ROOT/runtime/polymeteo_healthcheck.txt"

find_bot_pids() {
    ps aux 2>/dev/null | grep '[p]olymeteo_unified.py' | awk '{print $2}'
}

if [ -f "$PID_FILE" ]; then
    PID="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "${PID}" ] && kill -0 "$PID" 2>/dev/null; then
        echo "Останавливаю бота (PID: $PID)..."
        kill "$PID"
        sleep 2
        if kill -0 "$PID" 2>/dev/null; then
            echo "Процесс ещё жив, отправляю SIGKILL..."
            kill -9 "$PID"
        fi
        rm -f "$PID_FILE" "$LOCK_FILE" "$HEALTHCHECK_FILE"
        echo "Бот остановлен."
        exit 0
    fi
fi

FALLBACK_PIDS="$(find_bot_pids || true)"
if [ -n "${FALLBACK_PIDS}" ]; then
    echo "PID-файл отсутствует, но найдены процессы: ${FALLBACK_PIDS//$'\n'/, }"
    while IFS= read -r FALLBACK_PID; do
        [ -n "$FALLBACK_PID" ] || continue
        kill "$FALLBACK_PID" 2>/dev/null || true
    done <<< "$FALLBACK_PIDS"
    sleep 2
    while IFS= read -r FALLBACK_PID; do
        [ -n "$FALLBACK_PID" ] || continue
        if kill -0 "$FALLBACK_PID" 2>/dev/null; then
            kill -9 "$FALLBACK_PID" 2>/dev/null || true
        fi
    done <<< "$FALLBACK_PIDS"
    rm -f "$PID_FILE" "$LOCK_FILE" "$HEALTHCHECK_FILE"
    echo "Все процессы бота остановлены."
    exit 0
fi

rm -f "$PID_FILE" "$LOCK_FILE" "$HEALTHCHECK_FILE"
echo "Бот и так не запущен."

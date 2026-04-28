#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RUNTIME_DIR="${POLYMETEO_RUNTIME_DIR:-$SCRIPT_DIR/runtime}"
PID_FILE="$RUNTIME_DIR/polymeteo.pid"
HEALTHCHECK_FILE="$RUNTIME_DIR/polymeteo_healthcheck.txt"

find_bot_pids() {
    ps aux 2>/dev/null | grep '[p]olymeteo_unified.py' | grep -F "$SCRIPT_DIR/polymeteo_unified.py" | awk '{print $2}'
}

PROCESS_OK=false
PID_VALUE=""
PROCESS_COUNT=0
if [ -f "$PID_FILE" ]; then
    PID_VALUE="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "${PID_VALUE}" ] && kill -0 "$PID_VALUE" 2>/dev/null; then
        PROCESS_OK=true
    fi
fi

ALL_PIDS="$(find_bot_pids || true)"
if [ -n "$ALL_PIDS" ]; then
    PROCESS_COUNT="$(printf '%s\n' "$ALL_PIDS" | awk 'NF {count++} END {print count+0}')"
fi

if [ "$PROCESS_OK" = false ]; then
    FALLBACK_PID="$(printf '%s\n' "$ALL_PIDS" | head -1 || true)"
    if [ -n "${FALLBACK_PID}" ]; then
        PID_VALUE="$FALLBACK_PID"
        PROCESS_OK=true
    fi
fi

HEALTH_OK=false
HEALTH_STATUS="missing"
LAST_HEARTBEAT=""
HEARTBEAT_AGE_SEC=""
DEGRADED_ENDPOINTS=""
HEALTH_PID=""
MINUTE_RUNTIME_STATUS=""
LAST_SUCCESSFUL_CYCLE_AT=""
CYCLE_STATUS=""
CYCLE_AGE_SECONDS=""
FAILED_SOURCES=""
STALE_SOURCES=""
PUBLISH_BLOCKED_CITIES=""
HEARTBEAT_OWNER_RUNNING=false

if [ -f "$HEALTHCHECK_FILE" ]; then
    LAST_HEARTBEAT="$(sed -n '1p' "$HEALTHCHECK_FILE")"
    HEALTH_STATUS_LINE="$(grep '^status=' "$HEALTHCHECK_FILE" | head -1 || true)"
    HEALTH_PID_LINE="$(grep '^pid=' "$HEALTHCHECK_FILE" | head -1 || true)"
    DEGRADED_LINE="$(grep '^degraded_endpoints=' "$HEALTHCHECK_FILE" | head -1 || true)"
    MINUTE_RUNTIME_LINE="$(grep '^minute_runtime_status=' "$HEALTHCHECK_FILE" | head -1 || true)"
    LAST_SUCCESS_LINE="$(grep '^last_successful_cycle_at=' "$HEALTHCHECK_FILE" | head -1 || true)"
    CYCLE_STATUS_LINE="$(grep '^cycle_status=' "$HEALTHCHECK_FILE" | head -1 || true)"
    CYCLE_AGE_LINE="$(grep '^cycle_age_seconds=' "$HEALTHCHECK_FILE" | head -1 || true)"
    FAILED_SOURCES_LINE="$(grep '^failed_sources=' "$HEALTHCHECK_FILE" | head -1 || true)"
    STALE_SOURCES_LINE="$(grep '^stale_sources=' "$HEALTHCHECK_FILE" | head -1 || true)"
    PUBLISH_BLOCKED_LINE="$(grep '^publish_blocked_cities=' "$HEALTHCHECK_FILE" | head -1 || true)"
    if [[ "$HEALTH_STATUS_LINE" == status=* ]]; then
        HEALTH_STATUS="${HEALTH_STATUS_LINE#status=}"
    else
        HEALTH_STATUS="legacy-ok"
    fi
    if [[ "$HEALTH_PID_LINE" == pid=* ]]; then
        HEALTH_PID="${HEALTH_PID_LINE#pid=}"
    fi
    DEGRADED_ENDPOINTS="${DEGRADED_LINE#degraded_endpoints=}"
    MINUTE_RUNTIME_STATUS="${MINUTE_RUNTIME_LINE#minute_runtime_status=}"
    LAST_SUCCESSFUL_CYCLE_AT="${LAST_SUCCESS_LINE#last_successful_cycle_at=}"
    CYCLE_STATUS="${CYCLE_STATUS_LINE#cycle_status=}"
    CYCLE_AGE_SECONDS="${CYCLE_AGE_LINE#cycle_age_seconds=}"
    FAILED_SOURCES="${FAILED_SOURCES_LINE#failed_sources=}"
    STALE_SOURCES="${STALE_SOURCES_LINE#stale_sources=}"
    PUBLISH_BLOCKED_CITIES="${PUBLISH_BLOCKED_LINE#publish_blocked_cities=}"

    if [ -n "$LAST_HEARTBEAT" ]; then
        NOW_TS="$(date -u +%s)"
        LAST_TS="$(python3 - <<'PY' "$LAST_HEARTBEAT"
from datetime import datetime
import sys
try:
    print(int(datetime.fromisoformat(sys.argv[1]).timestamp()))
except Exception:
    print(0)
PY
)"
        if [ "$LAST_TS" -gt 0 ]; then
            HEARTBEAT_AGE_SEC="$((NOW_TS - LAST_TS))"
            if [ -n "$HEALTH_PID" ] && kill -0 "$HEALTH_PID" 2>/dev/null; then
                HEARTBEAT_OWNER_RUNNING=true
            fi
            if [ "$HEARTBEAT_AGE_SEC" -lt 300 ] && [ "$HEALTH_STATUS" != "alert" ]; then
                if [ "$HEARTBEAT_OWNER_RUNNING" = true ]; then
                    if [ -z "$PID_VALUE" ] || [ "$HEALTH_PID" = "$PID_VALUE" ]; then
                        HEALTH_OK=true
                    fi
                fi
            fi
        fi
    fi
fi

echo "PID: ${PID_VALUE:-none}"
echo "Process: $PROCESS_OK"
echo "Process count: $PROCESS_COUNT"
echo "Healthcheck: $HEALTH_OK"
echo "Runtime status: $HEALTH_STATUS"
if [ -n "$LAST_HEARTBEAT" ]; then
    echo "Last heartbeat UTC: $LAST_HEARTBEAT"
fi
if [ -n "$HEARTBEAT_AGE_SEC" ]; then
    echo "Heartbeat age: ${HEARTBEAT_AGE_SEC}s"
fi
if [ -n "$HEALTH_PID" ]; then
    echo "Health PID: $HEALTH_PID"
fi
echo "Heartbeat owner running: $HEARTBEAT_OWNER_RUNNING"
if [ -n "$MINUTE_RUNTIME_STATUS" ]; then
    echo "Minute runtime status: $MINUTE_RUNTIME_STATUS"
fi
if [ -n "$CYCLE_STATUS" ]; then
    echo "Cycle status: $CYCLE_STATUS"
fi
if [ -n "$CYCLE_AGE_SECONDS" ]; then
    echo "Cycle age: ${CYCLE_AGE_SECONDS}s"
fi
if [ -n "$LAST_SUCCESSFUL_CYCLE_AT" ]; then
    echo "Last successful cycle UTC: $LAST_SUCCESSFUL_CYCLE_AT"
fi
if [ -n "$DEGRADED_ENDPOINTS" ]; then
    echo "Degraded endpoints: $DEGRADED_ENDPOINTS"
fi
if [ -n "$FAILED_SOURCES" ]; then
    echo "Failed sources: $FAILED_SOURCES"
fi
if [ -n "$STALE_SOURCES" ]; then
    echo "Stale sources: $STALE_SOURCES"
fi
if [ -n "$PUBLISH_BLOCKED_CITIES" ]; then
    echo "Publish blocked cities: $PUBLISH_BLOCKED_CITIES"
fi
if [ "$CYCLE_STATUS" = "warming_up" ]; then
    echo "Startup warmup: first minute cycle is still being assembled"
fi
if [ -n "$HEALTH_PID" ] && [ "$HEARTBEAT_OWNER_RUNNING" = false ]; then
    echo "Warning: heartbeat belongs to a process that is no longer running"
fi

if [ "$PROCESS_COUNT" -gt 1 ]; then
    echo "Duplicate processes detected: ${ALL_PIDS//$'\n'/, }"
    exit 1
fi

if [ "$PROCESS_OK" = true ] && [ "$HEALTH_OK" = true ]; then
    exit 0
fi
exit 1

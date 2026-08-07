#!/bin/bash
set -euo pipefail

REPO_ROOT="${POLYMETEO_HEALTH_REPO_ROOT:-$(cd "$(dirname "$0")/../.." && pwd)}"
RUNTIME_DIR="${POLYMETEO_RUNTIME_DIR:-$REPO_ROOT/runtime}"
HEALTH_PROFILE="${POLYMETEO_HEALTH_PROFILE:-full}"
PID_FILE="$RUNTIME_DIR/polymeteo.pid"
HEALTHCHECK_FILE="$RUNTIME_DIR/polymeteo_healthcheck.txt"
MINUTE_STATE_FILE="$RUNTIME_DIR/polymeteo_minute_state.json"
TRADE_SIGNAL_FILE="$RUNTIME_DIR/polytrade_signals.json"
PREVIEW_GATE_FILE="$REPO_ROOT/reports/analysis/preview_gate_log.csv"

find_bot_pids() {
    ps -Ao pid=,comm=,args= 2>/dev/null \
        | awk '
            $2 !~ /^(SCREEN|login|zsh|bash|sh|rg|awk|ps)$/ {
                # A shadow worker may legitimately pass polymeteo_unified.py
                # as data (for example --station-source).  Count the process
                # only when the first Python script in argv is the unified
                # runtime itself.
                for (i = 3; i <= NF; i++) {
                    if ($i ~ /(^|\/)polymeteo_unified\.py$/) {
                        print $1
                        break
                    }
                    if ($i ~ /(^|\/)[^\/[:space:]]+\.py$/) {
                        break
                    }
                }
            }
        ' \
        | sort -u
}

kill0_state() {
    local pid="${1:-}"
    if [ -z "$pid" ]; then
        echo "missing"
        return 0
    fi

    local err=""
    err="$(kill -0 "$pid" 2>&1)" || true
    if [ -z "$err" ]; then
        echo "running"
        return 0
    fi
    if echo "$err" | grep -qi "operation not permitted"; then
        echo "unknown"
        return 0
    fi
    echo "missing"
}

PROCESS_OK=false
PID_VALUE=""
PROCESS_COUNT=0
if [ -f "$PID_FILE" ]; then
    PID_VALUE="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "${PID_VALUE}" ]; then
        PID_STATE="$(kill0_state "$PID_VALUE")"
        if [ "$PID_STATE" = "running" ]; then
            PROCESS_OK=true
        elif [ "$PID_STATE" = "unknown" ]; then
            PROCESS_OK=true
        fi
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
            if [ -n "$HEALTH_PID" ]; then
                OWNER_STATE="$(kill0_state "$HEALTH_PID")"
                if [ "$OWNER_STATE" = "running" ]; then
                    HEARTBEAT_OWNER_RUNNING=true
                elif [ "$OWNER_STATE" = "unknown" ]; then
                    HEARTBEAT_OWNER_RUNNING=unknown
                fi
            fi
            if [ "$HEARTBEAT_AGE_SEC" -lt 300 ] && [ "$HEALTH_STATUS" != "alert" ]; then
                if [ "$HEARTBEAT_OWNER_RUNNING" = true ]; then
                    if [ -z "$PID_VALUE" ] || [ "$HEALTH_PID" = "$PID_VALUE" ]; then
                        HEALTH_OK=true
                    fi
                elif [ "$HEARTBEAT_OWNER_RUNNING" = unknown ]; then
                    HEALTH_OK=true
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
elif [ -n "$HEALTH_PID" ] && [ "$HEARTBEAT_OWNER_RUNNING" = unknown ]; then
    echo "Note: cannot verify heartbeat owner PID (operation not permitted); treating heartbeat as file-based only"
fi

DETAILED_STATUS=0
set +e
python3 - "$MINUTE_STATE_FILE" "$TRADE_SIGNAL_FILE" "$PREVIEW_GATE_FILE" "$PROCESS_OK" "$PROCESS_COUNT" "$HEARTBEAT_OWNER_RUNNING" "$HEALTH_PROFILE" <<'PY'
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except Exception as exc:
        return {"_load_error": str(exc)}


def parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def age_seconds_from_iso(value):
    dt = parse_dt(value)
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0, int((datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds()))


def max_status(current, candidate):
    return max(current, candidate)


minute_path = Path(sys.argv[1])
trade_path = Path(sys.argv[2])
preview_path = Path(sys.argv[3])
process_ok = str(sys.argv[4]).lower() == "true"
process_count = int(sys.argv[5] or 0)
heartbeat_owner_running = str(sys.argv[6]).lower()
health_profile = str(sys.argv[7] or "full").lower()
preview_required = health_profile != "collector"
status = 0

if not process_ok:
    print("Runtime process: CRITICAL not running")
    status = max_status(status, 2)
elif process_count != 1:
    print(f"Runtime process: CRITICAL process_count={process_count}")
    status = max_status(status, 2)
elif heartbeat_owner_running == "false":
    print("Runtime process: CRITICAL heartbeat owner is not running")
    status = max_status(status, 2)
elif heartbeat_owner_running == "unknown":
    print("Runtime process: DEGRADED heartbeat owner cannot be verified")
    status = max_status(status, 1)
else:
    print("Runtime process: OK")

minute = load_json(minute_path)
if not minute:
    print("Minute runtime JSON: CRITICAL missing")
    status = max_status(status, 2)
elif minute.get("_load_error"):
    print(f"Minute runtime JSON: CRITICAL parse_error={minute['_load_error']}")
    status = max_status(status, 2)
else:
    overall = minute.get("overall_status") or "unknown"
    print(f"Minute runtime JSON: {overall}")
    issues = minute.get("issues") if isinstance(minute.get("issues"), dict) else {}
    publish_blocked = set(str(item).upper() for item in (issues.get("publish_blocked_cities") or []))
    failed_cities = set(str(item).upper() for item in (issues.get("failed_cities") or []))
    stale_cities = set(str(item).upper() for item in (issues.get("stale_cities") or []))
    failed_sources = set(str(item) for item in (issues.get("failed_sources") or []))
    stale_sources = set(str(item) for item in (issues.get("stale_sources") or []))
    hko_passport_only = (
        overall == "alert"
        and publish_blocked
        and publish_blocked <= {"HKO"}
        and not failed_cities
        and not stale_cities
        and not failed_sources
        and not stale_sources
    )
    noncritical_source_only = (
        overall == "alert"
        and not publish_blocked
        and not failed_cities
        and not stale_cities
        and (failed_sources or stale_sources)
        and (failed_sources | stale_sources) <= {"taf_fetch", "forecast", "models", "satellite", "odds"}
    )
    if overall in {"down", "alert", "critical"}:
        if hko_passport_only:
            print("Minute runtime JSON: DEGRADED HKO passport isolation only")
            status = max_status(status, 1)
        elif noncritical_source_only:
            print("Minute runtime JSON: DEGRADED non-critical forecast/source issue only")
            status = max_status(status, 1)
        else:
            status = max_status(status, 2)
    elif overall not in {"healthy", "ok"}:
        status = max_status(status, 1)

    sources = minute.get("sources") or {}
    telegram = sources.get("telegram_listener")
    if telegram:
        tg_health = telegram.get("health_state") or "unknown"
        tg_status = telegram.get("status") or "unknown"
        tg_age = telegram.get("age_seconds")
        print(f"Telegram listener: {tg_status}/{tg_health} age={tg_age if tg_age is not None else '?'}s")
        if tg_health == "down" or tg_status in {"failed", "down"}:
            status = max_status(status, 2)
        elif tg_health != "healthy" or (isinstance(tg_age, (int, float)) and tg_age > 300):
            status = max_status(status, 1)
    else:
        print("Telegram listener: disabled/not reported")

    metar = sources.get("metar_pipeline") or {}
    metar_health = metar.get("health_state") or "unknown"
    metar_status = metar.get("status") or "unknown"
    metar_age = metar.get("age_seconds")
    metar_mode = metar.get("current_mode") or "unknown"
    print(f"METAR source: {metar_status}/{metar_health} mode={metar_mode} age={metar_age if metar_age is not None else '?'}s")
    if metar_health == "down" or metar_status in {"failed", "down"}:
        status = max_status(status, 2)
    elif metar_health != "healthy" or metar_status != "fresh" or (isinstance(metar_age, (int, float)) and metar_age > 3600):
        status = max_status(status, 1)

trade = load_json(trade_path)
if not trade:
    print("Trading snapshot: DEGRADED missing")
    status = max_status(status, 1)
elif trade.get("_load_error"):
    print(f"Trading snapshot: CRITICAL parse_error={trade['_load_error']}")
    status = max_status(status, 2)
else:
    generated = trade.get("generated_at_utc") or trade.get("generated_at")
    trade_age = age_seconds_from_iso(generated)
    city_count = trade.get("city_count")
    print(f"Trading snapshot: cities={city_count if city_count is not None else '?'} age={trade_age if trade_age is not None else '?'}s")
    if not city_count:
        status = max_status(status, 2)
    elif trade_age is None:
        status = max_status(status, 1)
    elif trade_age > 3600:
        status = max_status(status, 2)
    elif trade_age > 1200:
        status = max_status(status, 1)

if not preview_required:
    print("Preview gate: not applicable in collector-only health profile")
elif not preview_path.exists():
    print("Preview gate: DEGRADED missing")
    status = max_status(status, 1)
else:
    try:
        preview_age = max(0, int(datetime.now(timezone.utc).timestamp() - preview_path.stat().st_mtime))
        with preview_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        verdicts = {}
        for row in rows:
            verdict = row.get("preview_verdict") or "unknown"
            verdicts[verdict] = verdicts.get(verdict, 0) + 1
        verdict_text = ", ".join(f"{key}={value}" for key, value in sorted(verdicts.items())) or "empty"
        print(f"Preview gate: rows={len(rows)} age={preview_age}s verdicts={verdict_text}")
        if preview_age > 3600:
            status = max_status(status, 2)
        elif preview_age > 1800 or not rows:
            status = max_status(status, 1)
    except Exception as exc:
        print(f"Preview gate: CRITICAL parse_error={exc}")
        status = max_status(status, 2)

if status == 0:
    print("Detailed health: OK")
elif status == 1:
    print("Detailed health: DEGRADED")
else:
    print("Detailed health: CRITICAL")
sys.exit(status)
PY
DETAILED_STATUS=$?
set -e

FINAL_EXIT=0
if [ "$PROCESS_COUNT" -gt 1 ]; then
    echo "Duplicate processes detected: ${ALL_PIDS//$'\n'/, }"
    FINAL_EXIT=2
fi

if [ "$PROCESS_OK" = false ]; then
    FINAL_EXIT=2
elif [ "$HEALTH_OK" = false ] && [ "$FINAL_EXIT" -lt 1 ]; then
    FINAL_EXIT=1
fi

if [ "$DETAILED_STATUS" -gt "$FINAL_EXIT" ]; then
    FINAL_EXIT="$DETAILED_STATUS"
fi

exit "$FINAL_EXIT"

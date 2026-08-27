#!/usr/bin/env bash
set -euo pipefail

# Read-only early-capture loop for market-inertia upper-NO diagnostics.
# It repeatedly runs the existing daytime trigger to catch cheap NO quotes
# before they become after-fact artifacts. It never enables live/TG/risk and
# never places orders.

CODE_ROOT="${POLYMETEO_MARKET_INERTIA_ROOT_DIR:-/opt/polymeteo_releases/current}"
PERSISTENT_ROOT="${POLYMETEO_PERSISTENT_ROOT:-${POLYMETEO_MARKET_INERTIA_ROOT_DIR:-/opt/polymeteo_executor}}"
PROFILE="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE:-default}"
INTERVAL_DEFAULT="600"
MAX_RUNS_DEFAULT="36"
MAX_LOAD_DEFAULT="2.00"
RUNNER_MODE_DEFAULT="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-full}"
PREOPEN_PROFILE="0"
case "${PROFILE}" in
  asian_preopen)
    PREOPEN_PROFILE="1"
    MAX_RUNS_DEFAULT="72"
    ;;
  sync_preopen)
    PREOPEN_PROFILE="1"
    MAX_RUNS_DEFAULT="84"
    ;;
  euro_preopen|latam_preopen|us_east_preopen|us_central_preopen|us_mountain_preopen|us_pacific_preopen)
    PREOPEN_PROFILE="1"
    MAX_RUNS_DEFAULT="72"
    ;;
esac
if [[ "${PREOPEN_PROFILE}" == "1" ]]; then
  # Operator-only preopen profiles: fast_quote, bounded, read-only.
  INTERVAL_DEFAULT="300"
  MAX_LOAD_DEFAULT="1.75"
  RUNNER_MODE_DEFAULT="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-fast_quote}"
fi
INTERVAL_SEC="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_INTERVAL_SEC:-${INTERVAL_DEFAULT}}"
MAX_RUNS="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS:-${MAX_RUNS_DEFAULT}}"
MAX_LOAD_1M="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_LOAD_1M:-${MAX_LOAD_DEFAULT}}"
export POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE="${RUNNER_MODE_DEFAULT}"
LOG_DIR="${PERSISTENT_ROOT}/logs"
LOG_FILE="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_LOG:-${LOG_DIR}/weather_market_inertia_early_capture_loop.log}"
TRIGGER="${CODE_ROOT}/scripts/weather_market_inertia_daytime_trigger.sh"
TIMING_BOARD="${CODE_ROOT}/scripts/weather_market_inertia_capture_timing_board.py"
DRY_RUN="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN:-0}"
WAIT_UNTIL_READY="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_WAIT_UNTIL_READY:-0}"
GUARD_CHECK_SEC="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_GUARD_CHECK_SEC:-300}"
READINESS_JSON="${CODE_ROOT}/reports/analysis/weather_market_inertia_preopen_readiness_board.json"

timestamp_utc() {
  date -u +%Y-%m-%dT%H:%M:%SZ
}

load_ok() {
  python3 - "$MAX_LOAD_1M" <<'PY'
import os
import sys

max_load = float(sys.argv[1])
load1, _load5, _load15 = os.getloadavg()
if load1 <= max_load:
    print(f"load_ok load1={load1:.2f} max={max_load:.2f}")
    raise SystemExit(0)
print(f"load_skip load1={load1:.2f} max={max_load:.2f}")
raise SystemExit(1)
PY
}

refresh_timing_board() {
  if [[ ! -f "${TIMING_BOARD}" ]]; then
    return 0
  fi
  if python3 "${TIMING_BOARD}" >/dev/null 2>&1; then
    echo "[$(timestamp_utc)] run=${run_no} timing_refresh_done" >> "${LOG_FILE}"
  else
    echo "[$(timestamp_utc)] run=${run_no} timing_refresh_failed" >> "${LOG_FILE}"
  fi
}

if [[ "${DRY_RUN}" == "1" ]]; then
  echo "market_inertia_early_capture_loop dry_run=1 profile=${PROFILE} runner_mode=${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE} interval=${INTERVAL_SEC}s max_runs=${MAX_RUNS} max_load_1m=${MAX_LOAD_1M} trigger=${TRIGGER}"
  exit 0
fi

if [[ "${PREOPEN_PROFILE}" == "1" ]]; then
  while true; do
    python3 "${CODE_ROOT}/scripts/weather_market_inertia_preopen_readiness_board.py" >/dev/null
    set +e
    guard_output="$(python3 - "${READINESS_JSON}" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
summary = json.loads(path.read_text(encoding="utf-8")).get("summary", {})
status = summary.get("launch_guard_status")
allowed = bool(summary.get("real_run_allowed_now"))
seconds_until_start = int(summary.get("seconds_until_recommended_start") or 0)
if allowed:
    print(f"market_inertia_early_capture_loop launch_guard_ok status={status}")
    raise SystemExit(0)
print(
    f"market_inertia_early_capture_loop launch_guard_blocked status={status} "
    f"real_run_allowed_now={allowed} seconds_until_recommended_start={seconds_until_start}"
)
raise SystemExit(2)
PY
)"
    guard_rc=$?
    set -e
    echo "[$(timestamp_utc)] ${guard_output}"
    if [[ "${guard_rc}" == "0" ]]; then
      break
    fi
    if [[ "${WAIT_UNTIL_READY}" != "1" ]]; then
      exit "${guard_rc}"
    fi
    seconds_until_start="$(printf '%s\n' "${guard_output}" | sed -n 's/.*seconds_until_recommended_start=\([0-9][0-9]*\).*/\1/p' | tail -1)"
    if [[ -z "${seconds_until_start}" ]]; then
      seconds_until_start="${GUARD_CHECK_SEC}"
    fi
    sleep_for="${GUARD_CHECK_SEC}"
    if [[ "${seconds_until_start}" -gt 0 && "${seconds_until_start}" -lt "${sleep_for}" ]]; then
      sleep_for="${seconds_until_start}"
    fi
    echo "[$(timestamp_utc)] market_inertia_early_capture_loop wait_until_ready=1 sleep=${sleep_for}s"
    sleep "${sleep_for}"
  done
fi

mkdir -p "${LOG_DIR}"

echo "[$(timestamp_utc)] market_inertia_early_capture_loop start profile=${PROFILE} runner_mode=${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE} interval=${INTERVAL_SEC}s max_runs=${MAX_RUNS} max_load_1m=${MAX_LOAD_1M}" >> "${LOG_FILE}"

run_no=0
while [[ "${MAX_RUNS}" == "0" || "${run_no}" -lt "${MAX_RUNS}" ]]; do
  run_no=$((run_no + 1))
  echo "[$(timestamp_utc)] run=${run_no} check_load" >> "${LOG_FILE}"
  if load_ok >> "${LOG_FILE}" 2>&1; then
    echo "[$(timestamp_utc)] run=${run_no} trigger_start" >> "${LOG_FILE}"
    if bash "${TRIGGER}" >> "${LOG_FILE}" 2>&1; then
      echo "[$(timestamp_utc)] run=${run_no} trigger_done" >> "${LOG_FILE}"
      refresh_timing_board
    else
      echo "[$(timestamp_utc)] run=${run_no} trigger_failed" >> "${LOG_FILE}"
    fi
  else
    echo "[$(timestamp_utc)] run=${run_no} skipped_high_load" >> "${LOG_FILE}"
  fi
  sleep "${INTERVAL_SEC}"
done

echo "[$(timestamp_utc)] market_inertia_early_capture_loop done runs=${run_no}" >> "${LOG_FILE}"

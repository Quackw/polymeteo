#!/usr/bin/env bash
set -euo pipefail

# Read-only early-capture loop for market-inertia upper-NO diagnostics.
# It repeatedly runs the existing daytime trigger to catch cheap NO quotes
# before they become after-fact artifacts. It never enables live/TG/risk and
# never places orders.

ROOT_DIR="${POLYMETEO_MARKET_INERTIA_ROOT_DIR:-/opt/polymeteo_executor}"
PROFILE="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE:-default}"
INTERVAL_DEFAULT="600"
MAX_RUNS_DEFAULT="36"
MAX_LOAD_DEFAULT="2.00"
RUNNER_MODE_DEFAULT="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-full}"
if [[ "${PROFILE}" == "asian_preopen" ]]; then
  # Operator-only profile for WSSS/WMKK/ZSPD: start before 02:00 Kyiv,
  # keep fast_quote mode, and stay bounded/read-only.
  INTERVAL_DEFAULT="180"
  MAX_RUNS_DEFAULT="130"
  MAX_LOAD_DEFAULT="2.75"
  RUNNER_MODE_DEFAULT="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-fast_quote}"
fi
INTERVAL_SEC="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_INTERVAL_SEC:-${INTERVAL_DEFAULT}}"
MAX_RUNS="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS:-${MAX_RUNS_DEFAULT}}"
MAX_LOAD_1M="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_LOAD_1M:-${MAX_LOAD_DEFAULT}}"
export POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE="${RUNNER_MODE_DEFAULT}"
LOG_DIR="${ROOT_DIR}/logs"
LOG_FILE="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_LOG:-${LOG_DIR}/weather_market_inertia_early_capture_loop.log}"
TRIGGER="${ROOT_DIR}/scripts/weather_market_inertia_daytime_trigger.sh"
DRY_RUN="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN:-0}"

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

if [[ "${DRY_RUN}" == "1" ]]; then
  echo "market_inertia_early_capture_loop dry_run=1 profile=${PROFILE} runner_mode=${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE} interval=${INTERVAL_SEC}s max_runs=${MAX_RUNS} max_load_1m=${MAX_LOAD_1M} trigger=${TRIGGER}"
  exit 0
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
    else
      echo "[$(timestamp_utc)] run=${run_no} trigger_failed" >> "${LOG_FILE}"
    fi
  else
    echo "[$(timestamp_utc)] run=${run_no} skipped_high_load" >> "${LOG_FILE}"
  fi
  sleep "${INTERVAL_SEC}"
done

echo "[$(timestamp_utc)] market_inertia_early_capture_loop done runs=${run_no}" >> "${LOG_FILE}"

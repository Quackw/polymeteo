#!/usr/bin/env bash
set -euo pipefail

# Read-only intraday trigger for weather market-inertia boards.
# No live flags, no TG, no risk limits, no orders, no threshold changes.

ROOT_DIR="/opt/polymeteo_executor"
LOG_DIR="${ROOT_DIR}/logs"
LOCK_FILE="/tmp/weather_market_inertia_daytime_runner.lock"
RUNNER="${ROOT_DIR}/scripts/weather_market_inertia_daytime_runner.py"
TRUTH_AUDIT="${ROOT_DIR}/scripts/weather_brain_truth_audit.py"
LOG_FILE="${LOG_DIR}/weather_market_inertia_daytime_runner.log"
RUNNER_MODE="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-full}"

mkdir -p "${LOG_DIR}"

{
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) weather_market_inertia_daytime_trigger start ==="
  cd "${ROOT_DIR}"
  flock -n "${LOCK_FILE}" bash -c "python3 '${TRUTH_AUDIT}' && python3 '${RUNNER}' --mode '${RUNNER_MODE}'"
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) weather_market_inertia_daytime_trigger done ==="
} >> "${LOG_FILE}" 2>&1

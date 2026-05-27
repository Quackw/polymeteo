#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

mkdir -p logs runtime

if [[ -f "runtime/telegram_outbound_disabled" ]]; then
  echo "Signal alerter not started: runtime/telegram_outbound_disabled is present."
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') signal_alerter_start_blocked_by_telegram_kill_switch" >> logs/signal_alerter.log
  exit 0
fi

if [[ -f "runtime/alerts_disabled" ]]; then
  echo "Signal alerter not started: runtime/alerts_disabled is present."
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') signal_alerter_start_blocked_by_alerts_kill_switch" >> logs/signal_alerter.log
  exit 0
fi

PID_FILE="runtime/signal_alerter.pid"
if [[ -f "${PID_FILE}" ]]; then
  OLD_PID="$(cat "${PID_FILE}" 2>/dev/null || true)"
  if [[ "${OLD_PID}" =~ ^[1-9][0-9]*$ ]] && kill -0 "${OLD_PID}" >/dev/null 2>&1; then
    echo "Signal alerter is already running. PID=${OLD_PID}"
    exit 0
  fi
  rm -f "${PID_FILE}"
fi

INTERVAL_SEC="${SIGNAL_ALERTER_INTERVAL_SEC:-300}"
nohup bash -c '
  while true; do
    python3 -u scripts/signal_alerter.py --once --interval-sec "${SIGNAL_ALERTER_INTERVAL_SEC:-300}"
    status="$?"
    if [[ "${status}" != "0" ]]; then
      printf "[%s] signal_alerter once-cycle exited with status=%s; supervisor will retry\n" "$(date -u +"%Y-%m-%dT%H:%M:%SZ")" "${status}"
    fi
    sleep "${SIGNAL_ALERTER_INTERVAL_SEC:-300}"
  done
' > logs/signal_alerter.log 2>&1 &
PID="$!"
echo "${PID}" > "${PID_FILE}"

sleep 1

if kill -0 "${PID}" >/dev/null 2>&1; then
  echo "Signal alerter started. PID=${PID}"
  echo "PID file: ${PID_FILE}"
  echo "Log: logs/signal_alerter.log"
else
  rm -f "${PID_FILE}"
  echo "Signal alerter failed to start. Check logs/signal_alerter.log" >&2
  exit 1
fi

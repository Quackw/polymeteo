#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p logs runtime

lock_file="${POLYMETEO_THERMAL_CORE_LIVE_MICRO_LOCK:-runtime/thermal_core_live_micro_runner.lock}"
exec 9>"$lock_file"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') thermal_core_live_micro_runner_already_active"
  exit 0
fi

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

export POLYMETEO_AUTO_BOT_ENABLED=false
export POLYMETEO_AUTO_BOT_MODE=shadow
export POLYMETEO_AUTO_BOT_ALLOWED_SIDES="${POLYMETEO_AUTO_BOT_ALLOWED_SIDES:-NO}"
export POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN="${POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN:-1}"
export POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false
if [[ -n "${POLYMETEO_THERMAL_CORE_AUTO_BOT_REHEARSAL_ENABLED:-}" ]]; then
  export POLYMETEO_AUTO_BOT_ENABLED="$POLYMETEO_THERMAL_CORE_AUTO_BOT_REHEARSAL_ENABLED"
fi

export POLYMETEO_LIVE_ONLY_THERMAL_CORE_POST_PEAK_NO="${POLYMETEO_LIVE_ONLY_THERMAL_CORE_POST_PEAK_NO:-true}"
export POLYMETEO_LIVE_TRADING_ENABLED=false
export POLYMETEO_LIVE_TRADING_CONFIRM=
export POLYMETEO_UPPER_NO_MICRO_LIVE_ARM_CONFIRM="${POLYMETEO_UPPER_NO_MICRO_LIVE_ARM_CONFIRM:-${POLYMETEO_LIVE_UPPER_NO_CONFIRM:-}}"
export POLYMETEO_LIVE_MAX_STAKE_USD="${POLYMETEO_LIVE_MAX_STAKE_USD:-1}"
export POLYMETEO_LIVE_BASE_STAKE_USD="${POLYMETEO_LIVE_BASE_STAKE_USD:-1}"
export POLYMETEO_LIVE_STRONG_STAKE_USD="${POLYMETEO_LIVE_STRONG_STAKE_USD:-1}"
export POLYMETEO_LIVE_DAILY_BUDGET_USD="${POLYMETEO_LIVE_DAILY_BUDGET_USD:-10}"
export POLYMETEO_LIVE_TOTAL_BUDGET_USD="${POLYMETEO_LIVE_TOTAL_BUDGET_USD:-0}"
export POLYMETEO_LIVE_MAX_ORDERS_PER_DAY="${POLYMETEO_LIVE_MAX_ORDERS_PER_DAY:-2}"
export POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY="${POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY:-true}"
export POLYMETEO_LIVE_ALLOW_RESEARCH_MICRO_PROBE="${POLYMETEO_LIVE_ALLOW_RESEARCH_MICRO_PROBE:-false}"
export POLYMETEO_LIVE_LOSS_STREAK_STOP_ENABLED="${POLYMETEO_LIVE_LOSS_STREAK_STOP_ENABLED:-false}"
export POLYMETEO_PRINTED_BUCKET_EARLY_ALERTS_ENABLED=false
export POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED=false
export POLYMETEO_UPPER_NO_COMBINED_TG_ALERTS_ENABLED="${POLYMETEO_UPPER_NO_COMBINED_TG_ALERTS_ENABLED:-false}"
export POLYMETEO_WEATHER_BRAIN_PREFLIP_TG_ALERTS_ENABLED="${POLYMETEO_WEATHER_BRAIN_PREFLIP_TG_ALERTS_ENABLED:-true}"
export POLYMETEO_STRICT_PAPER_TG_ALERTS_ENABLED="${POLYMETEO_STRICT_PAPER_TG_ALERTS_ENABLED:-true}"
export POLYMETEO_THERMAL_CORE_RUN_LEGACY_EARLY="${POLYMETEO_THERMAL_CORE_ALLOW_LEGACY_EARLY:-0}"
export POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT="${POLYMETEO_THERMAL_CORE_ALLOW_AUTO_BOT:-0}"
export POLYMETEO_THERMAL_CORE_RUN_CANDIDATE_GENERATOR="${POLYMETEO_THERMAL_CORE_ALLOW_CANDIDATE_GENERATOR:-0}"
export POLYMETEO_THERMAL_CORE_RUN_NEAR_DEAL_ALERTS="${POLYMETEO_THERMAL_CORE_ALLOW_NEAR_DEAL_ALERTS:-0}"
export POLYMETEO_THERMAL_CORE_RUN_UPPER_NO_COMBINED_ALERTS="${POLYMETEO_THERMAL_CORE_ALLOW_UPPER_NO_COMBINED_ALERTS:-0}"
export POLYMETEO_THERMAL_CORE_RUN_LIVE_FILL_ALERTS="${POLYMETEO_THERMAL_CORE_ALLOW_LIVE_FILL_ALERTS:-0}"
export POLYMETEO_THERMAL_CORE_RUN_HERBIE_SHADOW="${POLYMETEO_THERMAL_CORE_ALLOW_HERBIE_SHADOW:-1}"

interval="${POLYMETEO_THERMAL_CORE_LIVE_MICRO_INTERVAL_SEC:-60}"
python_bin="${POLYMETEO_PYTHON_BIN:-$PWD/.venv/bin/python}"
if [[ ! -x "$python_bin" ]]; then
  python_bin="${POLYMETEO_PYTHON_BIN:-python3}"
fi
step_timeout_sec="${POLYMETEO_THERMAL_CORE_STEP_TIMEOUT_SEC:-180}"
herbie_step_timeout_sec="${POLYMETEO_THERMAL_CORE_HERBIE_STEP_TIMEOUT_SEC:-900}"
# Herbie shadow is report-only and expensive on the 1-vCPU VPS.
# Refresh it no more than every 2 hours by default so it remains available
# without competing with the main paper/brain/control cycle every hour.
herbie_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_HERBIE_REFRESH_INTERVAL_SEC:-7200}"
herbie_load_wait_attempts="${POLYMETEO_THERMAL_CORE_HERBIE_LOAD_WAIT_ATTEMPTS:-3}"
herbie_load_wait_sleep_sec="${POLYMETEO_THERMAL_CORE_HERBIE_LOAD_WAIT_SLEEP_SEC:-60}"
printed_exit_monitor_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_PRINTED_EXIT_MONITOR_REFRESH_INTERVAL_SEC:-300}"
upper_no_exit_monitor_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_UPPER_NO_EXIT_MONITOR_REFRESH_INTERVAL_SEC:-300}"
bucket_flip_quote_capture_repair_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_BUCKET_FLIP_QUOTE_CAPTURE_REPAIR_REFRESH_INTERVAL_SEC:-3600}"
# This board is historical evidence only and repeatedly hits the step timeout
# on the 1-vCPU VPS, so keep it from competing with Herbie/current paper loops.
forward_core_evidence_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_FORWARD_CORE_EVIDENCE_REFRESH_INTERVAL_SEC:-21600}"
pre_signal_evidence_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_PRE_SIGNAL_EVIDENCE_REFRESH_INTERVAL_SEC:-3600}"
weather_brain_intraday_replay_refresh_interval_sec="${POLYMETEO_WEATHER_BRAIN_INTRADAY_REPLAY_REFRESH_INTERVAL_SEC:-3600}"
weather_brain_consensus_shadow_refresh_interval_sec="${POLYMETEO_WEATHER_BRAIN_CONSENSUS_SHADOW_REFRESH_INTERVAL_SEC:-3600}"
runtime_artifact_rotation_refresh_interval_sec="${POLYMETEO_RUNTIME_ARTIFACT_ROTATION_REFRESH_INTERVAL_SEC:-3600}"
runtime_artifact_rotation_apply="${POLYMETEO_RUNTIME_ARTIFACT_ROTATION_APPLY:-1}"
herbie_max_load_per_cpu="${POLYMETEO_THERMAL_CORE_HERBIE_MAX_LOAD_PER_CPU:-1.75}"
herbie_active_window_only="${POLYMETEO_THERMAL_CORE_HERBIE_ACTIVE_WINDOW_ONLY:-1}"
herbie_quality_focus_max_cities="${POLYMETEO_THERMAL_CORE_HERBIE_QUALITY_FOCUS_MAX_CITIES:-3}"
herbie_max_active_cities="${POLYMETEO_THERMAL_CORE_HERBIE_MAX_ACTIVE_CITIES:-8}"

run_py() {
  local script_path="$1"
  shift
  if [[ ! -f "$script_path" ]]; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') step_missing_skipped ${script_path}"
    return 0
  fi
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') step_start ${script_path} timeout_sec=${step_timeout_sec}"
  if timeout "$step_timeout_sec" "$python_bin" "$script_path" "$@" 9>&-; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') step_done ${script_path}"
  else
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') step_timeout_or_failed ${script_path}"
  fi
}

run_herbie_py() {
  local script_path="$1"
  shift
  local runner_path="scripts/run_polymeteo2_conda_herbie.sh"
  if [[ ! -x "$runner_path" ]]; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_runner_missing_skipped ${runner_path}"
    return 127
  fi
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_step_start ${script_path} timeout_sec=${herbie_step_timeout_sec}"
  if timeout "$herbie_step_timeout_sec" "$runner_path" "$script_path" "$@" 9>&-; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_step_done ${script_path}"
    return 0
  fi
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_step_timeout_or_failed ${script_path}"
  return 1
}

step_refresh_due() {
  local output_path="$1"
  local interval_sec="$2"
  "$python_bin" -c '
from __future__ import annotations

import sys
import time
from pathlib import Path

path = Path(sys.argv[1])
try:
    interval = int(float(sys.argv[2]))
except (TypeError, ValueError):
    interval = 0

if interval <= 0 or not path.exists():
    raise SystemExit(0)

age_sec = time.time() - path.stat().st_mtime
raise SystemExit(0 if age_sec >= interval else 1)
' "$output_path" "$interval_sec"
}

run_py_if_due() {
  local output_path="$1"
  local interval_sec="$2"
  local throttle_label="$3"
  shift 3
  local script_path="$1"
  shift
  if step_refresh_due "$output_path" "$interval_sec"; then
    run_py "$script_path" "$@"
  else
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') ${throttle_label}_throttled interval_sec=${interval_sec}"
  fi
}

run_runtime_artifact_rotation_if_due() {
  local output_path="reports/analysis/runtime_artifact_rotation.json"
  if ! step_refresh_due "$output_path" "$runtime_artifact_rotation_refresh_interval_sec"; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') runtime_artifact_rotation_throttled interval_sec=${runtime_artifact_rotation_refresh_interval_sec}"
    return 0
  fi
  if [[ "$runtime_artifact_rotation_apply" == "1" ]]; then
    run_py scripts/rotate_polymeteo_runtime_artifacts.py --apply
  else
    run_py scripts/rotate_polymeteo_runtime_artifacts.py
  fi
}

herbie_shadow_runtime_ready() {
  local runner_path="scripts/run_polymeteo2_conda_herbie.sh"
  [[ -x "$runner_path" ]] || return 1
  timeout 60 "$runner_path" -c 'import herbie, xarray, cfgrib, eccodes, metpy' 9>&- >/dev/null 2>&1
}

herbie_shadow_refresh_due() {
  local latest_path="${POLYMETEO_THERMAL_CORE_HERBIE_LATEST_PATH:-reports/analysis/polymeteo_2_0_herbie_bucket_probabilities_latest.json}"
  "$python_bin" -c '
from __future__ import annotations

import sys
import time
from pathlib import Path

path = Path(sys.argv[1])
try:
    interval_sec = int(float(sys.argv[2]))
except (TypeError, ValueError):
    interval_sec = 0

if interval_sec <= 0 or not path.exists():
    raise SystemExit(0)

age_sec = time.time() - path.stat().st_mtime
raise SystemExit(0 if age_sec >= interval_sec else 1)
' "$latest_path" "$herbie_refresh_interval_sec"
}

herbie_shadow_load_ok() {
  "$python_bin" -c '
from __future__ import annotations

import os
import sys

try:
    max_load_per_cpu = float(sys.argv[1])
except (TypeError, ValueError):
    max_load_per_cpu = 0.0

if max_load_per_cpu <= 0:
    raise SystemExit(0)

load1, _load5, _load15 = os.getloadavg()
cpu_count = max(1, os.cpu_count() or 1)
load_per_cpu = load1 / cpu_count
raise SystemExit(0 if load_per_cpu <= max_load_per_cpu else 1)
' "$herbie_max_load_per_cpu"
}

herbie_shadow_wait_for_load_ok() {
  if herbie_shadow_load_ok; then
    return 0
  fi
  local attempt=1
  while (( attempt <= herbie_load_wait_attempts )); do
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_shadow_load_wait attempt=${attempt}/${herbie_load_wait_attempts} sleep_sec=${herbie_load_wait_sleep_sec} max_load_per_cpu=${herbie_max_load_per_cpu}"
    sleep "$herbie_load_wait_sleep_sec" 9>&-
    if herbie_shadow_load_ok; then
      return 0
    fi
    attempt=$((attempt + 1))
  done
  return 1
}

herbie_shadow_active_cities() {
  if [[ -n "${POLYMETEO_THERMAL_CORE_HERBIE_SHADOW_CITIES:-}" ]]; then
    printf '%s\n' "$POLYMETEO_THERMAL_CORE_HERBIE_SHADOW_CITIES"
    return 0
  fi
  if [[ "$herbie_active_window_only" != "1" ]]; then
    return 0
  fi
  "$python_bin" -c '
from __future__ import annotations

import json
import sys
from pathlib import Path

from scripts.polymeteo_2_0_herbie_probe import PILOT_CITIES

strict_window_path = Path("reports/analysis/weather_brain_strict_window_blocker_board.json")
strict_signal_path = Path("reports/analysis/weather_brain_strict_paper_signal_board.json")
quality_action_path = Path("reports/analysis/weather_brain_quality_repair_action_board.json")

try:
    quality_focus_limit = int(sys.argv[1])
except (IndexError, ValueError):
    quality_focus_limit = 3
try:
    max_active_cities = int(sys.argv[2])
except (IndexError, ValueError):
    max_active_cities = 8

allowed_timing = {"entry_window", "sniper_window_watch"}
allowed_blockers = {"probability_surface_quality", "bucket_alignment", "strategy_not_selected"}
cities: list[str] = []
known_cities = set(PILOT_CITIES)

def add_city(icao: str) -> None:
    icao = str(icao or "").strip().upper()
    if icao and icao in known_cities and icao not in cities:
        cities.append(icao)

if strict_window_path.exists():
    try:
        rows = json.loads(strict_window_path.read_text(encoding="utf-8")).get("rows") or []
    except Exception:
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        timing = str(row.get("city_timing_status") or row.get("paper_timing_label") or "")
        blocker = str(row.get("window_blocker_class") or "")
        next_action = str(row.get("next_action") or "").lower()
        if timing not in allowed_timing and blocker not in allowed_blockers and "herbie" not in next_action:
            continue
        add_city(str(row.get("icao") or ""))

if strict_signal_path.exists():
    try:
        rows = json.loads(strict_signal_path.read_text(encoding="utf-8")).get("rows") or []
    except Exception:
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        timing = str(row.get("city_timing_status") or row.get("paper_timing_label") or "")
        next_action = str(row.get("telegram_primary_next_action") or row.get("effective_next_action") or "").lower()
        probability_method = str(row.get("preflip_candidate_probability_method") or "")
        telegram_blockers = row.get("telegram_blockers") or []
        blocker_text = " ".join(str(item) for item in telegram_blockers) if isinstance(telegram_blockers, list) else str(telegram_blockers)
        if timing not in allowed_timing:
            continue
        if (
            "herbie" not in next_action
            and probability_method != "fallback_forecast_bucket_normal"
            and "fallback_probability_surface" not in blocker_text
        ):
            continue
        add_city(str(row.get("icao") or ""))

if quality_focus_limit > 0 and quality_action_path.exists():
    try:
        quality_rows = json.loads(quality_action_path.read_text(encoding="utf-8")).get("rows") or []
    except Exception:
        quality_rows = []
    added = 0
    for row in quality_rows:
        if added >= quality_focus_limit:
            break
        if not isinstance(row, dict):
            continue
        domain = str(row.get("domain") or "")
        priority = str(row.get("priority") or "")
        next_action = str(row.get("next_action") or "").lower()
        surface_status = str(row.get("herbie_surface_status") or "")
        if domain != "current_probability_context" or priority not in {"P0", "P1", "P2"}:
            continue
        if "herbie" not in next_action and surface_status != "not_requested_in_active_subset":
            continue
        before = len(cities)
        add_city(str(row.get("icao") or ""))
        if len(cities) > before:
            added += 1

if cities:
    selected = cities if max_active_cities <= 0 else cities[:max_active_cities]
    print(",".join(selected))
' "$herbie_quality_focus_max_cities" "$herbie_max_active_cities"
}

append_auto_bot_loop_log() {
  "$python_bin" - <<'PY' 9>&-
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

report_path = Path("reports/analysis/polymeteo_2_0_auto_bot.json")
if not report_path.exists():
    raise SystemExit(0)

payload = json.loads(report_path.read_text(encoding="utf-8"))
config = payload.get("config") if isinstance(payload.get("config"), dict) else {}
summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
mode = str(config.get("mode") or "paper")
log_name = "intraday_auto_live_loop.jsonl" if mode == "live" else "intraday_auto_paper_loop.jsonl"
row = {
    "timestamp_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    "status": "ok",
    "summary": dict(summary),
    "source": "thermal_core_live_micro_runner",
}
log_path = Path("logs") / log_name
log_path.parent.mkdir(parents=True, exist_ok=True)
with log_path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
PY
}

write_auto_bot_skipped_report() {
  "$python_bin" - <<'PY' 9>&-
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

report_path = Path("reports/analysis/polymeteo_2_0_auto_bot.json")
report_path.parent.mkdir(parents=True, exist_ok=True)
payload = {
    "schema_version": 1,
    "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    "mode": "auto_trading_bot_skipped",
    "read_only": True,
    "real_polymarket_order_sent": False,
    "status": "skipped_by_runner",
    "skip_reason": "POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT != 1",
    "config": {
        "mode": "shadow",
        "enabled": False,
        "notify_telegram": False,
    },
    "summary": {
        "selected": 0,
        "executed": 0,
        "blocked": 0,
        "live_orders": 0,
        "paper_orders": 0,
        "telegram_notifications": 0,
        "skipped_by_runner": 1,
    },
}
report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
}

while true; do
  cycle_ts="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  {
    echo "$cycle_ts thermal_core_live_micro_cycle_start"
    run_py scripts/polymarket_weather_topology_watchdog.py
    run_py scripts/polymarket_connection_hub.py
    run_py scripts/polymarket_quote_history_recorder.py
    run_py scripts/source_response_integrity_audit.py
    run_py scripts/source_conflict_resolution_board.py
    run_py scripts/source_passport_backfill.py
    run_py scripts/source_registry_status.py
    run_py scripts/source_thermal_movement_audit.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_CANDIDATE_GENERATOR" == "1" ]]; then
      run_py scripts/thermal_core_candidate_generator.py
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') candidate_generator_skipped"
    fi
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_LEGACY_EARLY" == "1" ]]; then
      run_py scripts/thermal_core_printed_bucket_early_executor.py
      run_py scripts/thermal_core_upper_no_early_executor.py
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') legacy_early_executors_skipped"
    fi
    run_py scripts/thermal_core_quote_enricher.py
    run_py scripts/thermal_core_upper_no_combined_live_candidate_audit.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_UPPER_NO_COMBINED_ALERTS" == "1" ]]; then
      run_py scripts/thermal_core_upper_no_combined_candidate_alert.py
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') upper_no_combined_candidate_alert_skipped"
    fi
    run_py scripts/thermal_core_strategy_promotion_audit.py
    run_py scripts/thermal_core_upper_no_micro_live_review_package.py
    run_py scripts/thermal_core_upper_no_micro_live_evidence_gap.py
    run_py scripts/thermal_core_upper_no_micro_live_corridor.py
    run_py scripts/live_pool_builder.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT" == "1" ]]; then
      run_py scripts/polymeteo_2_0_auto_trading_bot.py
      append_auto_bot_loop_log
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') auto_trading_bot_skipped"
      write_auto_bot_skipped_report
    fi
    run_py scripts/thermal_core_live_review.py
    run_py scripts/thermal_core_active_window_audit.py
    run_py scripts/thermal_core_live_corridor.py
    run_py scripts/thermal_core_strategy_router.py
    run_py scripts/thermal_core_city_profile_audit.py
    run_py scripts/city_strategy_assignment_worklist.py
    run_py scripts/city_passport_matrix.py
    run_py scripts/city_upgrade_path.py
    run_py scripts/polymarket_account_position_importer.py
    run_py scripts/weather_market_intel_audit.py
    run_py scripts/strategy_registry_status.py
    run_py scripts/thermal_core_market_lag_detector.py
    run_py scripts/thermal_core_bucket_flip_watch.py
    run_py scripts/thermal_core_missed_repricing_journal.py
    run_py scripts/thermal_core_bucket_flip_v2_quote_path_audit.py
    run_py scripts/thermal_core_bucket_flip_strategy_simulator.py
    run_py scripts/thermal_core_bucket_flip_exit_monitor.py
    run_py_if_due reports/analysis/bucket_flip_quote_capture_repair_board.json "$bucket_flip_quote_capture_repair_refresh_interval_sec" bucket_flip_quote_capture_repair scripts/bucket_flip_quote_capture_repair_board.py
    run_py scripts/thermal_core_bucket_flip_strategy_scoreboard.py
    run_py scripts/thermal_core_yes_lp_repricing_simulator.py
    run_py scripts/thermal_core_yes_lp_exit_monitor.py
    run_py scripts/thermal_core_quote_exit_bridge_audit.py
    run_py scripts/thermal_core_strategy_evolution_lab.py
    run_py_if_due reports/analysis/thermal_core_printed_bucket_early_exit_monitor.json "$printed_exit_monitor_refresh_interval_sec" printed_exit_monitor scripts/thermal_core_printed_bucket_early_exit_monitor.py
    run_py_if_due reports/analysis/thermal_core_upper_no_early_exit_monitor.json "$upper_no_exit_monitor_refresh_interval_sec" upper_no_exit_monitor scripts/thermal_core_upper_no_early_exit_monitor.py
    run_py scripts/thermal_core_paper_order_simulator.py
    run_py scripts/thermal_core_paper_order_closeout.py
    run_py scripts/thermal_core_pre_peak_stall_promotion_audit.py
    run_py scripts/thermal_core_pattern_inventory_audit.py
    run_py scripts/c_group_upgrade_worklist.py
    run_py scripts/post_peak_temporal_safety_audit.py
    run_py scripts/thermal_core_early_entry_audit.py
    run_py scripts/thermal_core_blocker_audit.py
    run_py scripts/thermal_core_trade_blocker_action_audit.py
    run_py scripts/thermal_core_near_deal_watch.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_NEAR_DEAL_ALERTS" == "1" ]]; then
      run_py scripts/thermal_core_near_deal_alert_watcher.py
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') near_deal_alert_watcher_skipped"
    fi
    run_py scripts/stabilization_day_audit.py
    run_py scripts/degraded_city_live_unblock_audit.py
    run_py scripts/source_conflict_sensitivity_audit.py
    run_py scripts/source_grade_sensitivity_audit.py
    run_py scripts/hko_zgsz_source_conflict_drilldown.py
    run_py scripts/thermal_core_hard_source_drilldown.py
    run_py scripts/p0_source_settlement_repair_drilldown.py
    run_py scripts/source_runtime_repair_worklist.py
    run_py scripts/source_runtime_repair_progress.py
    run_py scripts/source_runtime_repair_clearance_review.py
    run_py scripts/source_runtime_tail_drilldown.py
    run_py scripts/source_quality_execution_board.py
    run_py scripts/source_tail_evidence_journal.py
    run_py scripts/source_weak_grade_evidence_board.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_HERBIE_SHADOW" == "1" ]]; then
      if herbie_shadow_refresh_due; then
        if herbie_shadow_wait_for_load_ok; then
          if herbie_shadow_runtime_ready; then
            herbie_city_args=()
            herbie_shadow_cities="$(herbie_shadow_active_cities || true)"
            if [[ -n "$herbie_shadow_cities" ]]; then
              echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_shadow_active_cities ${herbie_shadow_cities}"
              herbie_city_args=(--cities "$herbie_shadow_cities")
            fi
            run_herbie_py scripts/polymeteo_2_0_herbie_tmax_shadow.py "${herbie_city_args[@]}"
            run_herbie_py scripts/polymeteo_2_0_herbie_bucket_probabilities.py
          else
            echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_shadow_runtime_unavailable"
          fi
        else
          echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_shadow_load_deferred max_load_per_cpu=${herbie_max_load_per_cpu}"
        fi
      else
        echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_shadow_refresh_throttled interval_sec=${herbie_refresh_interval_sec}"
      fi
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') herbie_shadow_refresh_skipped"
    fi
    run_py scripts/temperature_core_audit_board.py
    run_py scripts/heating_path_quality_board.py
    run_py scripts/weather_variable_impact_board.py
    run_py scripts/core_confidence_board.py
    run_py scripts/bucket_probability_core_board.py
    run_py scripts/core_vs_market_board.py
    run_py scripts/bucket_ladder_health_board.py
    run_py scripts/weather_brain_city_profile_board.py
    run_py scripts/weather_brain_decision_board.py
    run_py scripts/run_weather_brain_truth_audit_if_inputs_changed.py --audit scripts/weather_brain_truth_audit.py
    run_py scripts/source_truth_scoreboard.py
    run_py scripts/weather_brain_gap_repair_board.py
    run_py scripts/weather_brain_settled_truth_monitor.py
    run_py scripts/weather_brain_full_coverage_audit.py
    run_py scripts/weather_brain_active_p0_drilldown_board.py
    run_py scripts/weather_brain_city_lesson_queue.py
    run_py scripts/weather_brain_lesson_engine.py
    run_py scripts/weather_brain_rulebook_application_audit.py
    run_py scripts/probability_calibration_board.py
    run_py_if_due reports/analysis/forward_core_evidence_board.json "$forward_core_evidence_refresh_interval_sec" forward_core_evidence scripts/forward_core_evidence_board.py
    run_py scripts/core_error_board.py
    run_py scripts/thermal_core_remaining_blockers_audit.py
    run_py scripts/forecast_above_daymax_edge_audit.py
    run_py scripts/thermal_core_live_gap_audit.py
    run_py scripts/polymeteo_2_0_daily_shortlist.py
    run_py scripts/polymeteo_2_0_live_readiness.py
    run_py scripts/thermal_core_live_bridge_audit.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_LIVE_FILL_ALERTS" == "1" ]]; then
      run_py scripts/polymeteo_2_0_live_fill_alert_watcher.py
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') live_fill_alert_watcher_skipped"
    fi
    run_py scripts/polymeteo_system_puzzle_audit.py
    run_py scripts/polymeteo_super_model_edge_audit.py
    run_py scripts/weather_core_watch_evidence_queue.py --fast
    run_py scripts/weather_core_watch_evidence_freshness_board.py
    run_py scripts/weather_core_helicopter_promotion_matrix.py
    run_py scripts/weather_core_helicopter_quality_audit.py
    run_py scripts/weather_core_helicopter_entry_simulator.py
    run_py scripts/weather_core_helicopter_promotion_gate.py
    run_py scripts/weather_core_pre_helicopter_detector.py
    run_py_if_due reports/analysis/weather_core_pre_signal_evidence_journal.json "$pre_signal_evidence_refresh_interval_sec" pre_signal_evidence scripts/weather_core_pre_signal_evidence_journal.py --fast
    run_py scripts/weather_core_signal_survival_board.py
    run_py scripts/weather_core_money_promotion_ladder.py
    run_py scripts/weather_core_forward_closeout_v2.py
    run_py scripts/strategy_forward_monitor.py
    run_py scripts/signal_quality_execution_board.py
    run_py scripts/weather_core_manual_micro_package.py
    run_py scripts/city_money_readiness_board.py
    run_py scripts/money_promotion_action_board.py
    run_py scripts/current_stake_readiness_board.py
    run_py scripts/strategy_quality_execution_board.py
    run_py scripts/strategy_inventory_quality_board.py
    run_py scripts/pre_peak_stall_upper_no_drilldown.py
    run_py scripts/core_quality_execution_board.py
    run_py scripts/polymeteo_quality_command_center.py
    run_py scripts/quality_closure_action_plan.py
    run_py scripts/source_forward_quality_workbench.py
    run_py scripts/source_forward_target_tracker.py
    run_py scripts/d_group_repair_worklist.py
    run_py scripts/city_strategy_assignment_worklist.py
    run_py scripts/city_consistency_repair_worklist.py
    run_py scripts/city_repair_to_money_pipeline.py
    run_py scripts/printed_bucket_market_lag_v2_money_promotion_audit.py
    run_py scripts/printed_bucket_market_lag_v2_noise_filter_board.py
    run_py scripts/strategy_money_readiness_board.py
    run_py scripts/strategy_task_board.py
    run_py scripts/strategy_filter_tightening_board.py
    run_py scripts/strategy_playbook_board.py
    run_py scripts/strategy_decision_board.py
    run_py scripts/strategy_focus_execution_board.py
    run_py scripts/core_strategy_city_alignment_board.py
    run_py scripts/weather_brain_strategy_alignment_board.py
    # Refresh the quote/core surface immediately before the preflip -> strict
    # chain so downstream boards do not read an older market snapshot mid-cycle.
    run_py scripts/core_vs_market_board.py
    run_py scripts/weather_brain_pre_flip_alert_board.py
    run_py scripts/weather_brain_city_entry_timing_board.py
    # Refresh source/timing joins before the paper -> soft -> strict chain so
    # those boards do not read a prior-cycle source or timing snapshot.
    run_py scripts/weather_brain_source_reliability_drilldown_board.py
    run_py scripts/weather_brain_paper_trade_simulator.py
    run_py scripts/weather_brain_missed_opportunity_closeout_board.py
    run_py scripts/weather_brain_supported_closeout_diagnostic_board.py
    run_py scripts/weather_brain_soft_support_control_board.py
    # Gate audit/blocker boards must refresh before strict/go-no-go joins them.
    run_py scripts/weather_brain_telegram_gate_audit.py
    run_py scripts/weather_brain_telegram_blocker_board.py
    run_py scripts/weather_brain_strict_paper_signal_board.py
    run_py scripts/weather_brain_pre_flip_telegram_watcher.py
    run_py scripts/weather_brain_strict_paper_telegram_watcher.py
    run_py scripts/weather_brain_p2_money_repair_worklist.py
    run_py scripts/weather_brain_parallel_hardening_board.py
    run_py scripts/weather_brain_calibration_source_scoring_board.py
    run_py scripts/weather_brain_quality_repair_action_board.py
    run_py scripts/weather_brain_calibration_hardening_board.py
    run_py_if_due reports/analysis/weather_brain_intraday_replay.json "$weather_brain_intraday_replay_refresh_interval_sec" weather_brain_intraday_replay scripts/weather_brain_intraday_replay.py
    run_py scripts/weather_brain_probability_repair_board.py
    run_py scripts/weather_brain_settlement_city_verification_board.py
    run_py_if_due reports/analysis/weather_brain_consensus_vs_primary_shadow_board.json "$weather_brain_consensus_shadow_refresh_interval_sec" weather_brain_consensus_shadow scripts/weather_brain_consensus_vs_primary_shadow_board.py
    run_py scripts/telegram_signal_timing_vs_heating_board.py
    run_py scripts/telegram_signal_vs_resolve_board.py
    run_py scripts/weather_brain_tail_risk_board.py
    run_py scripts/weather_brain_model_statistics_board.py
    run_py scripts/weather_brain_proof_phase_board.py
    run_py scripts/weather_brain_timing_repair_board.py
    run_py scripts/telegram_alert_inventory_board.py
    run_py scripts/execution_money_readiness_board.py
    run_py scripts/money_blocker_audit_board.py
    run_py scripts/ladder_lift_drilldown_board.py
    run_py scripts/money_case_review.py
    run_py scripts/blocked_winners_vs_allowed_losers_audit.py
    run_py scripts/paper_pnl_attribution_board.py
    run_py scripts/strategy_money_lane_board.py
    run_py scripts/weather_brain_go_no_go_control_board.py
    run_py scripts/market_session_execution_watch.py
    run_py scripts/us_daytime_execution_watch.py
    run_py scripts/city_topic_closure_board.py
    run_py scripts/all_city_simulation_coverage_board.py
    run_py scripts/release_31_readiness_audit.py
    run_runtime_artifact_rotation_if_due
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') thermal_core_live_micro_cycle_done"
  } >> logs/thermal_core_live_micro_runner.log 2>&1
  sleep "$interval" 9>&-
done

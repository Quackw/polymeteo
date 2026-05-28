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

export POLYMETEO_AUTO_BOT_ENABLED="${POLYMETEO_AUTO_BOT_ENABLED:-false}"
export POLYMETEO_AUTO_BOT_MODE="${POLYMETEO_AUTO_BOT_MODE:-shadow}"
export POLYMETEO_AUTO_BOT_ALLOWED_SIDES=NO
export POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN="${POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN:-1}"
export POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM="${POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM:-false}"

export POLYMETEO_LIVE_ONLY_THERMAL_CORE_POST_PEAK_NO=true
export POLYMETEO_LIVE_TRADING_ENABLED="${POLYMETEO_LIVE_TRADING_ENABLED:-false}"
export POLYMETEO_LIVE_TRADING_CONFIRM="${POLYMETEO_LIVE_TRADING_CONFIRM:-}"
export POLYMETEO_LIVE_MAX_STAKE_USD="${POLYMETEO_LIVE_MAX_STAKE_USD:-1}"
export POLYMETEO_LIVE_BASE_STAKE_USD="${POLYMETEO_LIVE_BASE_STAKE_USD:-1}"
export POLYMETEO_LIVE_STRONG_STAKE_USD="${POLYMETEO_LIVE_STRONG_STAKE_USD:-1}"
export POLYMETEO_LIVE_DAILY_BUDGET_USD="${POLYMETEO_LIVE_DAILY_BUDGET_USD:-10}"
export POLYMETEO_LIVE_TOTAL_BUDGET_USD="${POLYMETEO_LIVE_TOTAL_BUDGET_USD:-20}"
export POLYMETEO_LIVE_MAX_ORDERS_PER_DAY=2
export POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY=true
export POLYMETEO_LIVE_ALLOW_RESEARCH_MICRO_PROBE=false
export POLYMETEO_LIVE_LOSS_STREAK_STOP_ENABLED=false
export POLYMETEO_PRINTED_BUCKET_EARLY_ALERTS_ENABLED=false
export POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED=false
export POLYMETEO_UPPER_NO_COMBINED_TG_ALERTS_ENABLED=true
export POLYMETEO_THERMAL_CORE_RUN_LEGACY_EARLY="${POLYMETEO_THERMAL_CORE_RUN_LEGACY_EARLY:-0}"
export POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT="${POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT:-0}"

interval="${POLYMETEO_THERMAL_CORE_LIVE_MICRO_INTERVAL_SEC:-60}"
python_bin="${POLYMETEO_PYTHON_BIN:-$PWD/.venv/bin/python}"
if [[ ! -x "$python_bin" ]]; then
  python_bin="${POLYMETEO_PYTHON_BIN:-python3}"
fi
while true; do
  cycle_ts="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  {
    echo "$cycle_ts thermal_core_live_micro_cycle_start"
    "$python_bin" scripts/polymarket_weather_topology_watchdog.py
    "$python_bin" scripts/source_response_integrity_audit.py
    "$python_bin" scripts/source_thermal_movement_audit.py
    "$python_bin" scripts/thermal_core_candidate_generator.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_LEGACY_EARLY" == "1" ]]; then
      "$python_bin" scripts/thermal_core_printed_bucket_early_executor.py
      "$python_bin" scripts/thermal_core_upper_no_early_executor.py
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') legacy_early_executors_skipped"
    fi
    "$python_bin" scripts/thermal_core_upper_no_combined_live_candidate_audit.py
    "$python_bin" scripts/thermal_core_upper_no_combined_candidate_alert.py
    "$python_bin" scripts/thermal_core_quote_enricher.py
    "$python_bin" scripts/thermal_core_live_review.py
    "$python_bin" scripts/thermal_core_active_window_audit.py
    "$python_bin" scripts/thermal_core_live_corridor.py
    "$python_bin" scripts/thermal_core_city_profile_audit.py
    "$python_bin" scripts/thermal_core_market_lag_detector.py
    "$python_bin" scripts/thermal_core_yes_lp_repricing_simulator.py
    "$python_bin" scripts/thermal_core_yes_lp_exit_monitor.py
    "$python_bin" scripts/thermal_core_printed_bucket_early_exit_monitor.py
    "$python_bin" scripts/thermal_core_upper_no_early_exit_monitor.py
    "$python_bin" scripts/thermal_core_paper_order_simulator.py
    "$python_bin" scripts/thermal_core_paper_order_closeout.py
    "$python_bin" scripts/thermal_core_pre_peak_stall_promotion_audit.py
    "$python_bin" scripts/thermal_core_strategy_promotion_audit.py
    "$python_bin" scripts/thermal_core_pattern_inventory_audit.py
    "$python_bin" scripts/thermal_core_upper_no_micro_live_review_package.py
    "$python_bin" scripts/post_peak_temporal_safety_audit.py
    "$python_bin" scripts/thermal_core_early_entry_audit.py
    "$python_bin" scripts/thermal_core_blocker_audit.py
    "$python_bin" scripts/thermal_core_near_deal_watch.py
    "$python_bin" scripts/thermal_core_near_deal_alert_watcher.py
    "$python_bin" scripts/stabilization_day_audit.py
    "$python_bin" scripts/degraded_city_live_unblock_audit.py
    "$python_bin" scripts/source_conflict_sensitivity_audit.py
    "$python_bin" scripts/source_grade_sensitivity_audit.py
    "$python_bin" scripts/thermal_core_hard_source_drilldown.py
    "$python_bin" scripts/thermal_core_remaining_blockers_audit.py
    "$python_bin" scripts/forecast_above_daymax_edge_audit.py
    "$python_bin" scripts/thermal_core_live_gap_audit.py
    "$python_bin" scripts/polymeteo_2_0_daily_shortlist.py
    "$python_bin" scripts/polymeteo_2_0_live_readiness.py
    if [[ "$POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT" == "1" ]]; then
      "$python_bin" scripts/polymeteo_2_0_auto_trading_bot.py
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') auto_trading_bot_skipped"
    fi
    "$python_bin" scripts/thermal_core_live_bridge_audit.py
    "$python_bin" scripts/polymeteo_2_0_live_fill_alert_watcher.py
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') thermal_core_live_micro_cycle_done"
  } >> logs/thermal_core_live_micro_runner.log 2>&1
  sleep "$interval"
done

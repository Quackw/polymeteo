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

export POLYMETEO_AUTO_BOT_ENABLED="${POLYMETEO_AUTO_BOT_ENABLED:-true}"
export POLYMETEO_AUTO_BOT_MODE=live
export POLYMETEO_AUTO_BOT_ALLOWED_SIDES=NO
export POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN="${POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN:-1}"
export POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=true

export POLYMETEO_LIVE_ONLY_THERMAL_CORE_POST_PEAK_NO=true
export POLYMETEO_LIVE_TRADING_ENABLED=true
export POLYMETEO_LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_MONEY_RISK
export POLYMETEO_LIVE_MAX_STAKE_USD="${POLYMETEO_LIVE_MAX_STAKE_USD:-1}"
export POLYMETEO_LIVE_BASE_STAKE_USD="${POLYMETEO_LIVE_BASE_STAKE_USD:-1}"
export POLYMETEO_LIVE_STRONG_STAKE_USD="${POLYMETEO_LIVE_STRONG_STAKE_USD:-1}"
export POLYMETEO_LIVE_DAILY_BUDGET_USD="${POLYMETEO_LIVE_DAILY_BUDGET_USD:-10}"
export POLYMETEO_LIVE_TOTAL_BUDGET_USD="${POLYMETEO_LIVE_TOTAL_BUDGET_USD:-20}"
export POLYMETEO_LIVE_MAX_ORDERS_PER_DAY=2
export POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY=true
export POLYMETEO_LIVE_ALLOW_RESEARCH_MICRO_PROBE=false
export POLYMETEO_LIVE_LOSS_STREAK_STOP_ENABLED=false

interval="${POLYMETEO_THERMAL_CORE_LIVE_MICRO_INTERVAL_SEC:-60}"
step_timeout="${POLYMETEO_THERMAL_CORE_LIVE_MICRO_STEP_TIMEOUT_SEC:-180}"
python_bin="${POLYMETEO_PYTHON_BIN:-$PWD/.venv/bin/python}"
if [[ ! -x "$python_bin" ]]; then
  python_bin="${POLYMETEO_PYTHON_BIN:-python3}"
fi

run_step() {
  local script_path="$1"
  local started_at
  local finished_at
  started_at="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  echo "$started_at step_start $script_path timeout_sec=$step_timeout"
  if command -v timeout >/dev/null 2>&1; then
    if ! timeout "$step_timeout" "$python_bin" "$script_path"; then
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') step_timeout_or_failed $script_path"
      return 1
    fi
  else
    if ! "$python_bin" "$script_path"; then
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') step_failed $script_path"
      return 1
    fi
  fi
  finished_at="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  echo "$finished_at step_done $script_path"
}

while true; do
  cycle_ts="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  {
    echo "$cycle_ts thermal_core_live_micro_cycle_start"
    run_step scripts/polymarket_weather_topology_watchdog.py || true
    run_step scripts/source_thermal_movement_audit.py || true
    run_step scripts/source_response_integrity_audit.py || true
    run_step scripts/thermal_core_candidate_generator.py || true
    run_step scripts/thermal_core_printed_bucket_early_executor.py || true
    run_step scripts/thermal_core_upper_no_early_executor.py || true
    run_step scripts/thermal_core_quote_enricher.py || true
    run_step scripts/thermal_core_live_review.py || true
    run_step scripts/thermal_core_active_window_audit.py || true
    run_step scripts/thermal_core_live_corridor.py || true
    run_step scripts/thermal_core_city_profile_audit.py || true
    run_step scripts/thermal_core_market_lag_detector.py || true
    run_step scripts/thermal_core_yes_lp_repricing_simulator.py || true
    run_step scripts/thermal_core_yes_lp_exit_monitor.py || true
    run_step scripts/thermal_core_yes_lp_subtype_audit.py || true
    run_step scripts/thermal_core_yes_lp_v2_corridor.py || true
    run_step scripts/thermal_core_yes_lp_v2_shadow_lab.py || true
    run_step scripts/thermal_core_yes_lp_v2_exit_monitor.py || true
    run_step scripts/thermal_core_yes_lp_v2_quality_audit.py || true
    run_step scripts/thermal_core_printed_bucket_early_exit_monitor.py || true
    run_step scripts/thermal_core_upper_no_early_exit_monitor.py || true
    run_step scripts/thermal_core_paper_order_simulator.py || true
    run_step scripts/thermal_core_paper_order_closeout.py || true
    run_step scripts/thermal_core_pre_peak_stall_promotion_audit.py || true
    run_step scripts/thermal_core_strategy_promotion_audit.py || true
    run_step scripts/thermal_core_pattern_inventory_audit.py || true
    run_step scripts/thermal_core_upper_no_micro_live_review_package.py || true
    run_step scripts/post_peak_temporal_safety_audit.py || true
    run_step scripts/thermal_core_early_entry_audit.py || true
    run_step scripts/thermal_core_blocker_audit.py || true
    run_step scripts/thermal_core_near_deal_watch.py || true
    run_step scripts/thermal_core_near_deal_alert_watcher.py || true
    run_step scripts/stabilization_day_audit.py || true
    run_step scripts/degraded_city_live_unblock_audit.py || true
    run_step scripts/source_conflict_sensitivity_audit.py || true
    run_step scripts/source_grade_sensitivity_audit.py || true
    run_step scripts/thermal_core_hard_source_drilldown.py || true
    run_step scripts/thermal_core_remaining_blockers_audit.py || true
    run_step scripts/forecast_above_daymax_edge_audit.py || true
    run_step scripts/thermal_core_live_gap_audit.py || true
    run_step scripts/polymeteo_2_0_daily_shortlist.py || true
    run_step scripts/polymeteo_2_0_live_readiness.py || true
    run_step scripts/polymeteo_2_0_auto_trading_bot.py || true
    run_step scripts/thermal_core_live_bridge_audit.py || true
    run_step scripts/polymeteo_2_0_live_fill_alert_watcher.py || true
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') thermal_core_live_micro_cycle_done"
  } >> logs/thermal_core_live_micro_runner.log 2>&1
  sleep "$interval"
done

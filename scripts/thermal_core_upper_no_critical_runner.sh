#!/usr/bin/env bash
set -euo pipefail

# Dedicated upper-NO critical refresh loop.
#
# This runner keeps the post_peak_upper_NO/pre_peak_stall_upper_NO reports fresh
# even if slower research/shadow strategies stall in the shared live-micro loop.
# It deliberately does not run the auto-bot and does not enable live money.

cd "$(dirname "$0")/.."
mkdir -p logs runtime reports/analysis

lock_file="${POLYMETEO_UPPER_NO_CRITICAL_LOCK:-runtime/thermal_core_upper_no_critical_runner.lock}"
exec 9>"$lock_file"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') thermal_core_upper_no_critical_runner_already_active"
  exit 0
fi

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

# Keep this runner report-only unless an operator explicitly changes the
# deployment contract later. The shared live safeguards remain the only place
# where money can be routed today.
export POLYMETEO_AUTO_BOT_ENABLED=false
export POLYMETEO_LIVE_TRADING_ENABLED=false
export POLYMETEO_LIVE_ALLOW_RESEARCH_MICRO_PROBE=false
export POLYMETEO_LIVE_ONLY_THERMAL_CORE_POST_PEAK_NO=true
export POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED="${POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED:-0}"
export POLYMETEO_UPPER_NO_CRITICAL_RUN_CANDIDATE_GENERATOR="${POLYMETEO_UPPER_NO_CRITICAL_ALLOW_CANDIDATE_GENERATOR:-0}"
export POLYMETEO_UPPER_NO_CRITICAL_RUN_LEGACY_EARLY="${POLYMETEO_UPPER_NO_CRITICAL_ALLOW_LEGACY_EARLY:-0}"

interval="${POLYMETEO_UPPER_NO_CRITICAL_INTERVAL_SEC:-60}"
step_timeout="${POLYMETEO_UPPER_NO_CRITICAL_STEP_TIMEOUT_SEC:-180}"
log_path="${POLYMETEO_UPPER_NO_CRITICAL_LOG:-logs/thermal_core_upper_no_critical_runner.log}"
status_path="${POLYMETEO_UPPER_NO_CRITICAL_STATUS_JSON:-reports/analysis/thermal_core_upper_no_critical_runner_status.json}"
python_bin="${POLYMETEO_PYTHON_BIN:-$PWD/.venv/bin/python}"
if [[ ! -x "$python_bin" ]]; then
  python_bin="${POLYMETEO_PYTHON_BIN:-python3}"
fi

run_step() {
  local script_path="$1"
  local started_at
  local finished_at
  started_at="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  echo "$started_at upper_no_critical_step_start $script_path timeout_sec=$step_timeout"
  if command -v timeout >/dev/null 2>&1; then
    if ! timeout "$step_timeout" "$python_bin" "$script_path" 9>&-; then
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') upper_no_critical_step_timeout_or_failed $script_path"
      return 1
    fi
  else
    if ! "$python_bin" "$script_path" 9>&-; then
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') upper_no_critical_step_failed $script_path"
      return 1
    fi
  fi
  finished_at="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  echo "$finished_at upper_no_critical_step_done $script_path"
}

write_status() {
  "$python_bin" - "$status_path" <<'PY'
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

status_path = Path(sys.argv[1])
analysis_dir = Path("reports/analysis")
paths = {
    "source": analysis_dir / "source_response_integrity_audit.json",
    "topology": analysis_dir / "polymarket_weather_topology_watchdog.json",
    "candidates": analysis_dir / "thermal_core_candidate_generator.json",
    "quote": analysis_dir / "thermal_core_quote_enricher.json",
    "review": analysis_dir / "thermal_core_live_review.json",
    "corridor": analysis_dir / "thermal_core_live_corridor.json",
    "blockers": analysis_dir / "thermal_core_blocker_audit.json",
    "near": analysis_dir / "thermal_core_near_deal_watch.json",
    "upper_exit": analysis_dir / "thermal_core_upper_no_early_exit_monitor.json",
    "upper_pkg": analysis_dir / "thermal_core_upper_no_micro_live_review_package.json",
    "readiness": analysis_dir / "polymeteo_live_readiness.json",
}

def load(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}

loaded = {name: load(path) for name, path in paths.items()}
source_summary = loaded["source"].get("summary") or {}
candidates_summary = loaded["candidates"].get("summary") or {}
quote_summary = loaded["quote"].get("summary") or {}
corridor_summary = loaded["corridor"].get("summary") or {}
blockers_summary = loaded["blockers"].get("summary") or {}
near_summary = loaded["near"].get("summary") or {}
upper_summary = loaded["upper_exit"].get("summary") or {}
pkg_summary = loaded["upper_pkg"].get("evidence_summary") or loaded["upper_pkg"].get("summary") or {}
readiness_summary = loaded["readiness"].get("summary") or loaded["readiness"]

status_counts = source_summary.get("status_counts") or {}
payload = {
    "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "mode": "thermal_core_upper_no_critical_runner_status",
    "contract": {
        "runner_scope": "upper_no_report_refresh_only",
        "auto_bot_enabled_by_runner": False,
        "live_trading_enabled_by_runner": False,
        "real_money_orders_allowed_by_runner": False,
    },
    "source_status_counts": status_counts,
    "source_critical": int(status_counts.get("critical") or 0),
    "candidate_rows": candidates_summary.get("rows"),
    "candidate_by_label": candidates_summary.get("by_label"),
    "quote_rows": quote_summary.get("rows"),
    "quote_by_label": quote_summary.get("by_label"),
    "pass_live_corridor": corridor_summary.get("pass_live_corridor"),
    "pass_shadow_corridor": corridor_summary.get("pass_shadow_corridor"),
    "near_miss": blockers_summary.get("near_miss") or corridor_summary.get("near_miss"),
    "near_cards": near_summary.get("cards"),
    "upper_no": {
        "early_orders": upper_summary.get("early_orders") or pkg_summary.get("early_orders"),
        "closed": upper_summary.get("closed") or pkg_summary.get("closed"),
        "wins": upper_summary.get("wins") or pkg_summary.get("wins"),
        "losses_or_flat": upper_summary.get("losses_or_flat") or pkg_summary.get("losses_or_flat"),
        "pending": upper_summary.get("pending") or pkg_summary.get("pending"),
        "paper_pnl_usd": upper_summary.get("paper_pnl_usd") or pkg_summary.get("paper_pnl_usd"),
        "win_rate_closed": upper_summary.get("win_rate_closed") or pkg_summary.get("win_rate_closed"),
        "review_verdict": loaded["upper_pkg"].get("review_verdict") or pkg_summary.get("review_verdict"),
        "micro_live_enabled": bool(loaded["upper_pkg"].get("micro_live_enabled") or pkg_summary.get("micro_live_enabled")),
        "real_polymarket_order_sent": bool(upper_summary.get("real_polymarket_order_sent") or pkg_summary.get("real_polymarket_order_sent")),
        "live_flags_changed": bool(upper_summary.get("live_flags_changed") or pkg_summary.get("live_flags_changed")),
    },
    "readiness_status": readiness_summary.get("status") if isinstance(readiness_summary, dict) else None,
    "source_paths": {name: str(path) for name, path in paths.items()},
}
status_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
PY
}

while true; do
  cycle_ts="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  {
    echo "$cycle_ts thermal_core_upper_no_critical_cycle_start"
    run_step scripts/polymarket_weather_topology_watchdog.py || true
    run_step scripts/source_thermal_movement_audit.py || true
    run_step scripts/source_response_integrity_audit.py || true
    if [[ "$POLYMETEO_UPPER_NO_CRITICAL_RUN_CANDIDATE_GENERATOR" == "1" ]]; then
      run_step scripts/thermal_core_candidate_generator.py || true
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') upper_no_critical_candidate_generator_skipped"
    fi
    if [[ "$POLYMETEO_UPPER_NO_CRITICAL_RUN_LEGACY_EARLY" == "1" ]]; then
      run_step scripts/thermal_core_upper_no_early_executor.py || true
    else
      echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') upper_no_critical_legacy_early_executor_skipped"
    fi
    run_step scripts/thermal_core_quote_enricher.py || true
    run_step scripts/thermal_core_live_review.py || true
    run_step scripts/thermal_core_active_window_audit.py || true
    run_step scripts/thermal_core_live_corridor.py || true
    run_step scripts/thermal_core_city_profile_audit.py || true
    run_step scripts/thermal_core_hard_source_drilldown.py || true
    run_step scripts/thermal_core_upper_no_early_exit_monitor.py || true
    run_step scripts/thermal_core_upper_no_shadow_integrity_audit.py || true
    run_step scripts/thermal_core_upper_no_entry_quality_audit.py || true
    run_step scripts/thermal_core_upper_no_micro_live_review_package.py || true
    run_step scripts/thermal_core_upper_no_micro_live_corridor.py || true
    run_step scripts/post_peak_temporal_safety_audit.py || true
    run_step scripts/thermal_core_early_entry_audit.py || true
    run_step scripts/thermal_core_blocker_audit.py || true
    run_step scripts/thermal_core_near_deal_watch.py || true
    run_step scripts/degraded_city_live_unblock_audit.py || true
    run_step scripts/thermal_core_remaining_blockers_audit.py || true
    run_step scripts/forecast_above_daymax_edge_audit.py || true
    run_step scripts/thermal_core_live_gap_audit.py || true
    run_step scripts/polymeteo_2_0_live_readiness.py || true
    run_step scripts/thermal_core_live_bridge_audit.py || true
    write_status || true
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') thermal_core_upper_no_critical_cycle_done"
  } >> "$log_path" 2>&1
  sleep "$interval" 9>&-
done

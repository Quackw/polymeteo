#!/usr/bin/env python3
"""Run the explicit intraday live automatic-bot loop for Polymeteo 2.0."""

from __future__ import annotations

from dataclasses import replace
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_strategy_risk_nightly import Step, run_steps, summarize_run  # noqa: E402


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_intraday_auto_live_run.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_intraday_auto_live_run.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def live_auto_bot_config():
    from trading.project_auto_trading_bot import load_auto_bot_config
    from scripts.polymeteo_autonomous_status import DEFAULT_ENV_FILE, parse_env_file

    env = dict(parse_env_file(DEFAULT_ENV_FILE))
    env.update(os.environ)
    cfg = load_auto_bot_config(env)
    return replace(cfg, mode="live")


def run_auto_trading_bot_live() -> Mapping[str, Any]:
    from trading.project_auto_trading_bot import run_auto_trading_bot

    return run_auto_trading_bot(config=live_auto_bot_config())


def run_live_order_fill_alert_watcher() -> Mapping[str, Any]:
    from trading.project_auto_trading_bot import run_live_order_fill_alert_watcher

    return run_live_order_fill_alert_watcher(config=live_auto_bot_config())


def default_steps() -> list[Step]:
    from trading.project_polymarket_live_executor import run_live_readiness_report
    from scripts.conditional_live_promotion_audit import run_conditional_live_promotion_audit
    from scripts.live_trade_autopsy import run_live_trade_autopsy
    from scripts.polymarket_account_position_importer import run_import as run_account_position_import
    from scripts.polymarket_position_signal_join import run_position_signal_join
    from scripts.polymeteo_2_0_city_trust_radar import run_city_trust_radar
    from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist
    from scripts.polymeteo_2_0_herbie_risk_filter import run_herbie_risk_filter
    from scripts.polymeteo_2_0_micro_live_replay import run_micro_live_replay
    from scripts.polymeteo_2_0_morning_strategy_risk_report import run_morning_strategy_risk_report
    from scripts.polymeteo_2_0_no_avoid_closeout import run_no_avoid_closeout
    from scripts.polymeteo_2_0_no_strategy_replay import run_no_strategy_replay
    from scripts.polymeteo_2_0_strategy_scoreboard import run_strategy_scoreboard
    from scripts.polymeteo_2_0_today_desk_replay import run_today_desk_replay
    from scripts.polymeteo_2_0_today_strategy_desk import run_today_strategy_desk
    from scripts.polymeteo_2_0_weatherbot_integration import run_weatherbot_integration
    from scripts.polymeteo_2_0_weatherbot_integration_closeout import run_weatherbot_integration_closeout
    from scripts.polymeteo_2_0_yes_ladder_candidates import run_yes_ladder_candidates
    from scripts.polymeteo_2_0_yes_lr_replay import run_yes_lr_replay
    from scripts.all_city_no_probe_scanner import run_all_city_no_probe_scanner
    from scripts.decision_coverage_audit import run_decision_coverage_audit
    from scripts.edge_radar_closeout_monitor import run_edge_radar_closeout_monitor
    from scripts.edge_radar_regime_miner import main as run_edge_radar_regime_miner
    from scripts.edge_radar_watchlist_candidates import run_edge_radar_watchlist_candidates
    from scripts.no_candidate_feed_watchdog import run_no_candidate_feed_watchdog
    from scripts.polymarket_connection_hub import run_polymarket_connection_hub
    from scripts.polymarket_weather_topology_watchdog import run_polymarket_weather_topology_watchdog
    from scripts.post_peak_temporal_safety_audit import run_post_peak_temporal_safety_audit
    from scripts.polymeteo_shadow_learning_firehose import run_shadow_learning_firehose
    from scripts.promotion_matrix_live_gate_audit import run_promotion_matrix_live_gate_audit
    from scripts.safety_recovery_audit import run_safety_recovery_audit
    from scripts.source_response_integrity_audit import run_source_response_integrity_audit
    from scripts.source_thermal_movement_audit import run_audit as run_source_thermal_movement_audit
    from scripts.thermal_core_active_window_audit import run_thermal_core_active_window_audit
    from scripts.thermal_core_blocker_audit import run_thermal_core_blocker_audit
    from scripts.thermal_core_bucket_flip_exit_monitor import run_thermal_core_bucket_flip_exit_monitor
    from scripts.thermal_core_bucket_flip_strategy_simulator import run_thermal_core_bucket_flip_strategy_simulator
    from scripts.thermal_core_bucket_flip_watch import run_thermal_core_bucket_flip_watch
    from scripts.thermal_core_candidate_generator import run_thermal_core_candidate_generator
    from scripts.thermal_core_city_profile_audit import run_thermal_core_city_profile_audit
    from scripts.thermal_core_closeout_monitor import run_thermal_core_closeout_monitor
    from scripts.thermal_core_feed_freshness_watchdog import run_thermal_core_feed_freshness_watchdog
    from scripts.thermal_core_live_corridor import run_thermal_core_live_corridor
    from scripts.thermal_core_live_review import run_thermal_core_live_review
    from scripts.thermal_core_market_lag_detector import run_thermal_core_market_lag_detector
    from scripts.thermal_core_missed_repricing_journal import run_thermal_core_missed_repricing_journal
    from scripts.thermal_core_near_deal_alert_watcher import run_thermal_core_near_deal_alert_watcher
    from scripts.thermal_core_near_deal_watch import run_thermal_core_near_deal_watch
    from scripts.thermal_core_paper_order_closeout import run_thermal_core_paper_order_closeout
    from scripts.thermal_core_paper_order_simulator import run_thermal_core_paper_order_simulator
    from scripts.thermal_core_post_peak_upper_no_live_readiness_audit import (
        run_thermal_core_post_peak_upper_no_live_readiness_audit,
    )
    from scripts.thermal_core_quote_enricher import run_thermal_core_quote_enricher
    from scripts.thermal_core_upper_no_micro_live_review_package import (
        run_thermal_core_upper_no_micro_live_review_package,
    )
    from scripts.thermal_core_yes_lp_exit_monitor import run_thermal_core_yes_lp_exit_monitor
    from scripts.thermal_core_yes_lp_repricing_simulator import run_thermal_core_yes_lp_repricing_simulator
    from scripts.thermal_core_yes_lp_subtype_audit import run_thermal_core_yes_lp_subtype_audit
    from scripts.thermal_core_yes_lp_v2_exit_monitor import run_thermal_core_yes_lp_v2_exit_monitor
    from scripts.thermal_core_yes_lp_v2_shadow_lab import run_thermal_core_yes_lp_v2_shadow_lab

    return [
        Step("herbie_risk_filter", run_herbie_risk_filter),
        Step("weatherbot_integration", run_weatherbot_integration),
        Step("yes_ladder_candidates", run_yes_ladder_candidates),
        Step("yes_lr_replay", run_yes_lr_replay),
        Step("weatherbot_integration_closeout", run_weatherbot_integration_closeout),
        Step("no_avoid_closeout", run_no_avoid_closeout),
        Step("no_strategy_replay", run_no_strategy_replay),
        Step("strategy_scoreboard", run_strategy_scoreboard),
        Step("city_trust_radar", run_city_trust_radar),
        Step("today_strategy_desk", run_today_strategy_desk),
        Step("source_thermal_movement_audit_pre_core", run_source_thermal_movement_audit),
        Step("thermal_core_candidate_generator", run_thermal_core_candidate_generator),
        Step("thermal_core_quote_enricher", run_thermal_core_quote_enricher),
        Step("thermal_core_live_review", run_thermal_core_live_review),
        Step("thermal_core_active_window_audit", run_thermal_core_active_window_audit),
        Step("thermal_core_live_corridor", run_thermal_core_live_corridor),
        Step("thermal_core_city_profile_audit", run_thermal_core_city_profile_audit),
        Step("thermal_core_market_lag_detector", run_thermal_core_market_lag_detector),
        Step("thermal_core_bucket_flip_watch", run_thermal_core_bucket_flip_watch),
        Step("thermal_core_bucket_flip_strategy_simulator", run_thermal_core_bucket_flip_strategy_simulator),
        Step("thermal_core_missed_repricing_journal", run_thermal_core_missed_repricing_journal),
        Step("thermal_core_bucket_flip_exit_monitor", run_thermal_core_bucket_flip_exit_monitor),
        Step("thermal_core_yes_lp_repricing_simulator", run_thermal_core_yes_lp_repricing_simulator),
        Step("thermal_core_yes_lp_exit_monitor", run_thermal_core_yes_lp_exit_monitor),
        Step("thermal_core_yes_lp_subtype_audit", run_thermal_core_yes_lp_subtype_audit),
        Step("thermal_core_yes_lp_v2_shadow_lab", run_thermal_core_yes_lp_v2_shadow_lab),
        Step("thermal_core_yes_lp_v2_exit_monitor", run_thermal_core_yes_lp_v2_exit_monitor),
        Step("thermal_core_paper_order_simulator", run_thermal_core_paper_order_simulator),
        Step("thermal_core_paper_order_closeout", run_thermal_core_paper_order_closeout),
        Step("thermal_core_closeout_monitor", run_thermal_core_closeout_monitor),
        Step("thermal_core_feed_freshness_watchdog", run_thermal_core_feed_freshness_watchdog),
        Step(
            "thermal_core_post_peak_upper_no_live_readiness_audit",
            run_thermal_core_post_peak_upper_no_live_readiness_audit,
        ),
        Step("thermal_core_blocker_audit", run_thermal_core_blocker_audit),
        Step("thermal_core_near_deal_watch", run_thermal_core_near_deal_watch),
        Step("thermal_core_near_deal_alert_watcher", run_thermal_core_near_deal_alert_watcher),
        Step("thermal_core_upper_no_micro_live_review_package", run_thermal_core_upper_no_micro_live_review_package),
        Step("post_peak_temporal_safety_audit", run_post_peak_temporal_safety_audit),
        Step("all_city_no_probe_scanner", run_all_city_no_probe_scanner),
        Step("edge_radar_regime_miner", run_edge_radar_regime_miner),
        Step("edge_radar_watchlist_candidates", run_edge_radar_watchlist_candidates),
        Step("daily_shortlist", run_daily_shortlist),
        Step("promotion_matrix_live_gate_audit", run_promotion_matrix_live_gate_audit),
        Step("polymarket_weather_topology_watchdog", run_polymarket_weather_topology_watchdog),
        Step("polymarket_connection_hub", run_polymarket_connection_hub),
        Step("source_thermal_movement_audit", run_source_thermal_movement_audit),
        Step("source_response_integrity_audit", run_source_response_integrity_audit),
        Step("no_candidate_feed_watchdog", run_no_candidate_feed_watchdog),
        Step("conditional_live_promotion_audit", run_conditional_live_promotion_audit),
        Step("live_readiness", run_live_readiness_report),
        Step("micro_live_replay", run_micro_live_replay),
        Step("polymarket_account_position_import", run_account_position_import),
        Step("live_trade_autopsy", run_live_trade_autopsy),
        Step("position_signal_join", run_position_signal_join),
        Step("auto_trading_bot_live", run_auto_trading_bot_live),
        Step("live_order_fill_alert_watcher", run_live_order_fill_alert_watcher),
        Step("safety_recovery_audit", run_safety_recovery_audit),
        Step("shadow_learning_firehose", run_shadow_learning_firehose),
        Step("edge_radar_closeout_monitor", run_edge_radar_closeout_monitor),
        Step("decision_coverage_audit", run_decision_coverage_audit),
        Step("today_desk_replay", run_today_desk_replay),
        Step("morning_strategy_risk_report", run_morning_strategy_risk_report),
    ]


def live_loop_steps() -> list[Step]:
    """Recurring live loop steps for the small Amsterdam executor.

    The full intraday report is intentionally heavier and remains available for
    manual runs. The systemd autobot loop keeps only the current signal sources
    needed for live selection: refresh city trust/risk context, rebuild today's
    strategy desk, refresh the shortlist, verify live readiness, then let the
    guarded executor decide.
    """
    from trading.project_polymarket_live_executor import run_live_readiness_report
    from scripts.live_trade_autopsy import run_live_trade_autopsy
    from scripts.build_city_promotion_review import build_outputs as run_city_promotion_review
    from scripts.polymeteo_2_0_city_trust_radar import run_city_trust_radar
    from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist
    from scripts.polymeteo_2_0_micro_live_replay import run_micro_live_replay
    from scripts.polymeteo_2_0_today_strategy_desk import run_today_strategy_desk
    from scripts.polymeteo_promotion_decision_review import build_rows as build_promotion_decision_rows
    from scripts.polymeteo_promotion_decision_review import write_outputs as write_promotion_decision_outputs
    from scripts.all_city_no_probe_scanner import run_all_city_no_probe_scanner
    from scripts.decision_coverage_audit import run_decision_coverage_audit
    from scripts.edge_radar_closeout_monitor import run_edge_radar_closeout_monitor
    from scripts.edge_radar_regime_miner import main as run_edge_radar_regime_miner
    from scripts.edge_radar_watchlist_candidates import run_edge_radar_watchlist_candidates
    from scripts.no_candidate_feed_watchdog import run_no_candidate_feed_watchdog
    from scripts.polymarket_connection_hub import run_polymarket_connection_hub
    from scripts.polymarket_weather_topology_watchdog import run_polymarket_weather_topology_watchdog
    from scripts.post_peak_temporal_safety_audit import run_post_peak_temporal_safety_audit
    from scripts.polymeteo_shadow_learning_firehose import run_shadow_learning_firehose
    from scripts.polymarket_account_position_importer import run_import as run_account_position_import
    from scripts.polymarket_position_signal_join import run_position_signal_join
    from scripts.promotion_matrix_live_gate_audit import run_promotion_matrix_live_gate_audit
    from scripts.safety_recovery_audit import run_safety_recovery_audit
    from scripts.source_response_integrity_audit import run_source_response_integrity_audit
    from scripts.source_thermal_movement_audit import run_audit as run_source_thermal_movement_audit
    from scripts.thermal_core_active_window_audit import run_thermal_core_active_window_audit
    from scripts.thermal_core_blocker_audit import run_thermal_core_blocker_audit
    from scripts.thermal_core_bucket_flip_exit_monitor import run_thermal_core_bucket_flip_exit_monitor
    from scripts.thermal_core_bucket_flip_strategy_simulator import run_thermal_core_bucket_flip_strategy_simulator
    from scripts.thermal_core_bucket_flip_watch import run_thermal_core_bucket_flip_watch
    from scripts.thermal_core_candidate_generator import run_thermal_core_candidate_generator
    from scripts.thermal_core_city_profile_audit import run_thermal_core_city_profile_audit
    from scripts.thermal_core_closeout_monitor import run_thermal_core_closeout_monitor
    from scripts.thermal_core_feed_freshness_watchdog import run_thermal_core_feed_freshness_watchdog
    from scripts.thermal_core_live_corridor import run_thermal_core_live_corridor
    from scripts.thermal_core_live_review import run_thermal_core_live_review
    from scripts.thermal_core_market_lag_detector import run_thermal_core_market_lag_detector
    from scripts.thermal_core_missed_repricing_journal import run_thermal_core_missed_repricing_journal
    from scripts.thermal_core_near_deal_alert_watcher import run_thermal_core_near_deal_alert_watcher
    from scripts.thermal_core_near_deal_watch import run_thermal_core_near_deal_watch
    from scripts.thermal_core_paper_order_closeout import run_thermal_core_paper_order_closeout
    from scripts.thermal_core_paper_order_simulator import run_thermal_core_paper_order_simulator
    from scripts.thermal_core_post_peak_upper_no_live_readiness_audit import (
        run_thermal_core_post_peak_upper_no_live_readiness_audit,
    )
    from scripts.thermal_core_quote_enricher import run_thermal_core_quote_enricher
    from scripts.thermal_core_upper_no_micro_live_review_package import (
        run_thermal_core_upper_no_micro_live_review_package,
    )
    from scripts.thermal_core_yes_lp_exit_monitor import run_thermal_core_yes_lp_exit_monitor
    from scripts.thermal_core_yes_lp_repricing_simulator import run_thermal_core_yes_lp_repricing_simulator
    from scripts.thermal_core_yes_lp_subtype_audit import run_thermal_core_yes_lp_subtype_audit
    from scripts.thermal_core_yes_lp_v2_exit_monitor import run_thermal_core_yes_lp_v2_exit_monitor
    from scripts.thermal_core_yes_lp_v2_shadow_lab import run_thermal_core_yes_lp_v2_shadow_lab

    def run_promotion_decision_review():
        return write_promotion_decision_outputs(build_promotion_decision_rows())

    return [
        Step("city_trust_radar", run_city_trust_radar),
        Step("city_promotion_review", run_city_promotion_review),
        Step("promotion_decision_review", run_promotion_decision_review),
        Step("today_strategy_desk", run_today_strategy_desk),
        Step("source_thermal_movement_audit_pre_core", run_source_thermal_movement_audit),
        Step("thermal_core_candidate_generator", run_thermal_core_candidate_generator),
        Step("thermal_core_quote_enricher", run_thermal_core_quote_enricher),
        Step("thermal_core_live_review", run_thermal_core_live_review),
        Step("thermal_core_active_window_audit", run_thermal_core_active_window_audit),
        Step("thermal_core_live_corridor", run_thermal_core_live_corridor),
        Step("thermal_core_city_profile_audit", run_thermal_core_city_profile_audit),
        Step("thermal_core_market_lag_detector", run_thermal_core_market_lag_detector),
        Step("thermal_core_bucket_flip_watch", run_thermal_core_bucket_flip_watch),
        Step("thermal_core_bucket_flip_strategy_simulator", run_thermal_core_bucket_flip_strategy_simulator),
        Step("thermal_core_missed_repricing_journal", run_thermal_core_missed_repricing_journal),
        Step("thermal_core_bucket_flip_exit_monitor", run_thermal_core_bucket_flip_exit_monitor),
        Step("thermal_core_yes_lp_repricing_simulator", run_thermal_core_yes_lp_repricing_simulator),
        Step("thermal_core_yes_lp_exit_monitor", run_thermal_core_yes_lp_exit_monitor),
        Step("thermal_core_yes_lp_subtype_audit", run_thermal_core_yes_lp_subtype_audit),
        Step("thermal_core_yes_lp_v2_shadow_lab", run_thermal_core_yes_lp_v2_shadow_lab),
        Step("thermal_core_yes_lp_v2_exit_monitor", run_thermal_core_yes_lp_v2_exit_monitor),
        Step("thermal_core_paper_order_simulator", run_thermal_core_paper_order_simulator),
        Step("thermal_core_paper_order_closeout", run_thermal_core_paper_order_closeout),
        Step("thermal_core_closeout_monitor", run_thermal_core_closeout_monitor),
        Step("thermal_core_feed_freshness_watchdog", run_thermal_core_feed_freshness_watchdog),
        Step(
            "thermal_core_post_peak_upper_no_live_readiness_audit",
            run_thermal_core_post_peak_upper_no_live_readiness_audit,
        ),
        Step("thermal_core_blocker_audit", run_thermal_core_blocker_audit),
        Step("thermal_core_near_deal_watch", run_thermal_core_near_deal_watch),
        Step("thermal_core_near_deal_alert_watcher", run_thermal_core_near_deal_alert_watcher),
        Step("thermal_core_upper_no_micro_live_review_package", run_thermal_core_upper_no_micro_live_review_package),
        Step("post_peak_temporal_safety_audit", run_post_peak_temporal_safety_audit),
        Step("all_city_no_probe_scanner", run_all_city_no_probe_scanner),
        Step("edge_radar_regime_miner", run_edge_radar_regime_miner),
        Step("edge_radar_watchlist_candidates", run_edge_radar_watchlist_candidates),
        Step("daily_shortlist", run_daily_shortlist),
        Step("promotion_matrix_live_gate_audit", run_promotion_matrix_live_gate_audit),
        Step("polymarket_weather_topology_watchdog", run_polymarket_weather_topology_watchdog),
        Step("polymarket_connection_hub", run_polymarket_connection_hub),
        Step("source_thermal_movement_audit", run_source_thermal_movement_audit),
        Step("source_response_integrity_audit", run_source_response_integrity_audit),
        Step("no_candidate_feed_watchdog", run_no_candidate_feed_watchdog),
        Step("live_readiness", run_live_readiness_report),
        Step("auto_trading_bot_live", run_auto_trading_bot_live),
        Step("live_order_fill_alert_watcher", run_live_order_fill_alert_watcher),
        Step("polymarket_account_position_import", run_account_position_import),
        Step("shadow_learning_firehose", run_shadow_learning_firehose),
        Step("edge_radar_closeout_monitor", run_edge_radar_closeout_monitor),
        Step("decision_coverage_audit", run_decision_coverage_audit),
        Step("micro_live_replay", run_micro_live_replay),
        Step("live_trade_autopsy", run_live_trade_autopsy),
        Step("position_signal_join", run_position_signal_join),
        Step("safety_recovery_audit", run_safety_recovery_audit),
    ]


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymeteo 2.0 Intraday Auto-Bot Live Run",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **explicit live auto-bot**. Real orders remain guarded by live flags, readiness, budgets, and runtime health.",
        "",
        "## Summary",
        "",
        f"- Status: **{summary.get('status')}**",
        f"- Steps: **{summary.get('ok')} ok / {summary.get('errors')} errors / {summary.get('steps')} total**",
        f"- Duration: **{summary.get('duration_s')}s**",
        f"- Failed steps: `{summary.get('failed_steps')}`",
        "",
        "## Steps",
        "",
        "| # | Step | Status | Duration | Key summary |",
        "|---:|---|---|---:|---|",
    ]
    for row in payload.get("steps") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("status") == "ok":
            summary_text = json.dumps(row.get("summary") or {}, ensure_ascii=False, sort_keys=True)
        else:
            summary_text = f"{row.get('error_type')}: {row.get('error')}"
        if len(summary_text) > 220:
            summary_text = summary_text[:217] + "..."
        lines.append(
            f"| {row.get('index')} | {row.get('step')} | {row.get('status')} | "
            f"{row.get('duration_s')}s | `{summary_text}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_intraday_auto_live(
    *,
    steps: Optional[Sequence[Step]] = None,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    continue_on_error: bool = True,
) -> Dict[str, Any]:
    rows = run_steps(list(steps) if steps is not None else default_steps(), continue_on_error=continue_on_error)
    payload: Dict[str, Any] = {
        "generated_at_utc": now_utc(),
        "mode": "explicit_auto_live_intraday",
        "schema_version": 1,
        "summary": summarize_run(rows),
        "steps": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_intraday_auto_live()
    summary = payload.get("summary") or {}
    print(
        "intraday_auto_live "
        f"status={summary.get('status')} "
        f"ok={summary.get('ok')} "
        f"errors={summary.get('errors')} "
        f"report={OUTPUT_MD}"
    )
    return 0 if summary.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: canonical nightly orchestrator for the repo-wide analysis contour.
"""

import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_backtest_verification import (
    load_source_verification_rows,
    build_source_reliability_diagnostics,
)
from forecast.project_confidence_calibration import run_confidence_calibration_diagnostics
from forecast.project_confidence_calibration_v3 import (
    build_confidence_calibration_v3_preview,
    render_confidence_calibration_v3_preview,
)
from evidence.project_source_health import write_source_health_reports
from evidence.project_source_daily_digest import (
    build_city_watchlist_rows,
    build_daily_source_report,
    build_source_alert_rows,
    build_verification_completeness_report,
    load_runtime_snapshot,
    select_operational_verification_by_city,
)
from evidence.project_source_monitor import (
    build_calibration_movement_over_time,
    build_city_support_trend,
    build_grade_distribution_trend,
    build_live_verification_monitor_report,
    build_sparse_field_monitor,
    build_verification_daily_trend,
)
from project_evidence_reports import (
    build_closeout_audit_summary_rows,
    build_local_source_conflict_rows,
    build_p0_nowcast_focus_rows,
    build_peak_timing_focus_rows,
    load_closeout_audit_rows,
    render_closeout_audit_report,
    render_local_source_conflict_report,
    render_p0_nowcast_focus_report,
    render_peak_timing_focus_report,
)
from evidence.project_source_pilot_eval import build_source_pilot_rows
from evidence.project_source_backtest import run_source_backtest_suite
from evidence.project_source_candidates import SOURCE_CANDIDATES
from evidence.project_source_speci_auto_pilot import (
    build_speci_auto_pilot_rows,
    render_speci_auto_pilot_report,
)
from evidence.project_operational_maturity import (
    build_confidence_activation_readiness,
    render_confidence_activation_criteria,
    render_confidence_rollout_plan,
    build_p0_decision_rows,
    render_p0_city_dossiers,
    render_operator_brief_style_guide,
    build_speci_auto_success_metrics,
    render_speci_auto_reeval_plan,
    build_nightly_artifact_integrity_rows,
    render_nightly_package_run_report,
    build_verification_scenario_rows,
    render_verification_scenario_library,
    build_source_stress_rows,
    render_source_stress_report,
    build_trade_eligibility_rules,
    render_polymarket_readiness_framework,
    render_trade_no_go_conditions,
    build_stage_progress_rows,
    render_evidence_maturity_roadmap,
)
from gates.project_threshold_policy import build_threshold_positioning_outputs
from gates.project_shadow_action_guardrails import build_guardrail_outputs
from forecast.project_ecmwf_ai_benchmark import build_ecmwf_ai_benchmark_outputs
from forecast.project_ecmwf_ai_deepening import build_ecmwf_ai_deepening_outputs
from market.project_market_repricing import build_market_repricing_outputs
from project_signal_quality import build_signal_quality_outputs
from market.project_market_edge_study import build_market_edge_study_outputs
from project_nightly_decision import build_nightly_decision_outputs
from project_monitoring import write_nightly_monitoring_outputs
from project_shadow_challenger import build_shadow_challenger_outputs
from analysis.decision_lab import build_decision_lab_outputs
from forecast.project_model_signal import (
    build_model_signal_rows,
    render_model_agreement_audit,
    render_model_signal_layer_report,
)
from project_hot_market_alerts import (
    build_hot_market_rows,
    render_alert_latency_audit,
    render_hot_market_alert_design,
    render_preconfirmation_rules,
)
from forecast.project_range_hint import (
    build_range_hint_rows,
    render_laddering_cases,
    render_range_hint_layer_report,
)
from forecast.project_historical_hint import (
    build_historical_hint_rows,
    render_backtest_support_audit,
    render_city_hist_pattern_map,
    render_historical_hint_calibration_report,
)
from project_source_reliability import (
    build_odds_reliability_rows,
    build_settlement_verification_rows,
    build_support_maturity_rows,
    render_odds_reliability_audit,
    render_settlement_verification_audit,
    render_source_health_upgrade_plan,
    render_support_maturity_map,
)
from project_nightly_system_audit import (
    build_nightly_system_case_rows,
    render_nightly_alert_timing,
    render_nightly_latency_audit,
    render_nightly_support_noise,
    render_nightly_system_summary,
    render_nightly_truth_divergence,
    write_nightly_cases_csv,
)
from legacy.project_fix_next_cities import (
    build_fix_next_city_rows,
    render_fix_next_cities_evidence,
    render_fix_next_city_actions,
    render_fix_next_city_transitions,
    write_fix_next_city_latency_csv,
)
from project_active_trading_watchlist import (
    build_active_trading_rows,
    render_active_trading_action_plan,
    render_active_trading_alert_timing,
    render_active_trading_status,
    render_active_trading_support_noise,
    render_active_trading_watchlist,
    write_active_trading_action_plan_csv,
    write_active_trading_truth_alignment_csv,
)
from gates.project_backtest_runtime_guard import build_backtest_runtime_guard_outputs
from project_backtest_operations import build_backtest_operations_outputs
from evidence.project_city_promotion_engine import build_city_promotion_outputs
from project_operator_dashboard import build_operator_dashboard_outputs
from project_settlement_intelligence import build_settlement_intelligence_outputs
from project_trading_console import build_trading_console_outputs
from project_operator_console_product import build_operator_console_product_outputs
from evidence.project_llbg_nightly_quality_pack import (
    LLBG_OPERATOR_CARD_PATH,
    LLBG_QUALITY_PACK_CSV_PATH,
    LLBG_QUALITY_PACK_DELTA_PATH,
    LLBG_QUALITY_PACK_MD_PATH,
    LLBG_QUALITY_STATUS_JSON_PATH,
    build_llbg_nightly_quality_pack_outputs,
)
from evidence.project_llbg_autonomous_watch import (
    LLBG_AUTONOMOUS_WATCH_CSV_PATH,
    LLBG_AUTONOMOUS_WATCH_MD_PATH,
    LLBG_BUCKET_POLICY_RANK_PATH,
    LLBG_CONSENSUS_REFRESH_PATH,
    LLBG_SOURCE_TRUST_REFRESH_PATH,
    LLBG_TIMING_LAG_AUDIT_PATH,
    build_llbg_autonomous_watch_outputs,
)
from analysis.project_green_cities_night_sweep import (
    GREEN_CITIES_DRIFT_CSV_PATH,
    GREEN_CITIES_EXCEPTIONS_PATH,
    GREEN_CITIES_STATUS_CSV_PATH,
    GREEN_CITIES_STATUS_MD_PATH,
    GREEN_CITIES_SUPPORT_READINESS_PATH,
    build_green_cities_night_sweep_outputs,
)
from analysis.project_night_paris_quality_pack import (
    NIGHT_PARIS_OPERATOR_CARD_PATH,
    NIGHT_PARIS_QUALITY_DELTA_PATH,
    NIGHT_PARIS_QUALITY_PACK_CSV_PATH,
    NIGHT_PARIS_QUALITY_PACK_MD_PATH,
    NIGHT_PARIS_QUALITY_STATUS_JSON_PATH,
    build_night_paris_quality_pack_outputs,
)
from legacy.project_paris_tmin_market import (
    PARIS_NIGHT_CARD_CURRENT_PATH,
    PARIS_TMIN_ARCHIVE_PATH,
    PARIS_TMIN_ARCHIVE_QUALITY_PATH,
    PARIS_TMIN_CLOSEOUT_LOG_PATH,
    PARIS_TMIN_CURRENT_MARKET_EDGE_PATH,
    PARIS_TMIN_MARKET_HISTORY_PATH,
    PARIS_TMIN_MONITORING_LOOP_PATH,
    PARIS_TMIN_NIGHTLY_LOG_PATH,
    PARIS_TMIN_OPERATIONAL_VERDICT_PATH,
    PARIS_TMIN_SETTLEMENT_CONTRACT_PATH,
    PARIS_TMIN_TRADING_RULES_PATH,
    write_paris_tmin_market_outputs,
)
from legacy.project_paris_tmin_settlement_verification import (
    PARIS_TMIN_SETTLEMENT_VERDICT_PATH,
    PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH,
    write_paris_tmin_settlement_verification_outputs,
)
from legacy.project_paris_tmin_forecast_calibration import (
    PARIS_TMIN_ECMWF_CALIBRATION_PATH,
    PARIS_TMIN_GFS_CALIBRATION_PATH,
    PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH,
    PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH,
    PARIS_TMIN_MODEL_CORRECTIONS_PATH,
    PARIS_TMIN_MODEL_DECISION_PATH,
    write_paris_tmin_forecast_calibration_outputs,
)
from legacy.project_paris_tmin_market_intelligence import (
    PARIS_TMIN_EDGE_PATTERNS_PATH,
    PARIS_TMIN_MARKET_BIAS_PROFILE_PATH,
    PARIS_TMIN_MARKET_BIAS_SUMMARY_PATH,
    PARIS_TMIN_MARKET_ODDS_HISTORY_PATH,
    PARIS_TMIN_TRADING_RULES_V2_PATH,
    write_paris_tmin_market_intelligence_outputs,
)
from project_trade_feed import load_trade_feed
from project_temperature_truth import (
    build_temperature_safety_rows,
    build_temperature_regression_rows,
    build_temperature_truth_rows,
    render_hard_max_alert_alignment_report,
    render_nightly_temperature_quality_report,
    render_temperature_role_split_report,
    render_temperature_safety_dashboard,
    render_settlement_alignment_report,
    render_temperature_decision_ladder_report,
    render_temperature_regression_audit_report,
    render_temperature_truth_contract_report,
)
from evidence.project_source_stratification import (
    build_city_regime_reliability,
    build_source_regime_reliability,
    build_verification_completeness_rows,
    build_verification_grade_distribution,
)
from scripts.build_final_card_flow_audit import build_final_card_flow_outputs
from scripts.polymeteo_backtest_post_analysis import (
    write_csv,
)
from scripts.polymeteo_source_action_plan import run_action_plan
from scripts.polymeteo_source_live_pipeline_debug import main as run_live_pipeline_debug
from scripts.polymeteo_source_reliability_diagnostics import run_diagnostics
from scripts.polymeteo_source_upgrade_package_helpers import (
    render_nightly_integration_changelog,
    run_optional_analysis_block,
)
from scripts.polymeteo_source_upgrade_package_artifacts import (
    build_expected_artifacts,
    build_upgrade_result_paths,
)
from scripts.polymeteo_source_upgrade_package_inputs import (
    build_source_freshness_outputs,
    ensure_backfilled_verification_rows,
)
from scripts.polymeteo_source_upgrade_package_reports import (
    build_city_reliability_rows,
    build_confidence_calibration_report,
    build_daily_report,
    build_upgrade_matrix_v2,
    flatten_backtest_suite,
)
from scripts.polymeteo_source_upgrade_package_cli import print_upgrade_result_paths


from scripts.polymeteo_source_upgrade_package_paths import *  # noqa: F403,F405,E402


def run_upgrade_package(repo_root: Path) -> Dict[str, object]:
    backfill_info = ensure_backfilled_verification_rows(repo_root)
    debug_result = run_live_pipeline_debug()
    diagnostics_result = run_diagnostics(repo_root)
    action_result = run_action_plan(repo_root)
    verification_rows = load_source_verification_rows()
    reliability_diagnostics = build_source_reliability_diagnostics(verification_rows)
    suite = run_source_backtest_suite(verification_rows)
    completeness_rows = sorted(
        build_verification_completeness_rows(verification_rows),
        key=lambda row: (row.get("non_null_rate") is None, row.get("non_null_rate") if row.get("non_null_rate") is not None else 1.0),
    )
    grade_rows = build_verification_grade_distribution(verification_rows)
    daily_trend_rows = build_verification_daily_trend(verification_rows)
    sparse_field_rows = build_sparse_field_monitor(verification_rows)
    grade_distribution_daily_rows = build_grade_distribution_trend(verification_rows)
    city_support_trend_rows = build_city_support_trend(verification_rows)
    calibration_result = run_confidence_calibration_diagnostics(verification_rows)
    calibration_v3_preview = build_confidence_calibration_v3_preview(verification_rows)
    calibration_movement_rows = build_calibration_movement_over_time(verification_rows)
    source_regime_rows = build_source_regime_reliability(verification_rows)
    city_regime_rows = build_city_regime_reliability(verification_rows)

    action_rows = action_result["action_rows"]
    city_reliability_rows = build_city_reliability_rows(action_rows, reliability_diagnostics)
    activation_readiness = build_confidence_activation_readiness(
        verification_rows=verification_rows,
        calibration_result=calibration_result,
        city_reliability_rows=city_reliability_rows,
    )
    upgrade_rows = build_upgrade_matrix_v2(action_rows)
    backtest_rows = flatten_backtest_suite(suite)
    pilot_rows = build_source_pilot_rows(SOURCE_CANDIDATES)
    pilot_focus_rows = [
        row
        for row in pilot_rows
        if row.get("source_name") in {
            "SPECI / METAR AUTO / higher-frequency airport obs",
            "Radar / precipitation nowcast",
            "Lightning data",
        }
    ]
    runtime_snapshot = load_runtime_snapshot(repo_root / "runtime/polymeteo_minute_state.json")
    module_status_rows: List[Dict[str, object]] = []
    _, source_health_status = run_optional_analysis_block(
        "project_source_health",
        lambda: {
            "source_health_table_md": repo_root / SOURCE_HEALTH_TABLE_MD_PATH,
            "source_health_table_csv": repo_root / SOURCE_HEALTH_TABLE_CSV_PATH,
            "rows": write_source_health_reports(
                runtime_snapshot,
                repo_root / SOURCE_HEALTH_TABLE_MD_PATH,
                repo_root / SOURCE_HEALTH_TABLE_CSV_PATH,
            ),
        },
    )
    module_status_rows.append(source_health_status)
    _, source_freshness_status = run_optional_analysis_block(
        "source_freshness_runtime_status",
        lambda: build_source_freshness_outputs(repo_root, runtime_snapshot),
    )
    module_status_rows.append(source_freshness_status)
    _, market_repricing_status = run_optional_analysis_block(
        "project_market_repricing",
        lambda: build_market_repricing_outputs(repo_root=repo_root),
    )
    module_status_rows.append(market_repricing_status)
    _, signal_quality_status = run_optional_analysis_block(
        "project_signal_quality",
        lambda: build_signal_quality_outputs(repo_root),
    )
    module_status_rows.append(signal_quality_status)
    _, market_edge_status = run_optional_analysis_block(
        "project_market_edge_study",
        lambda: build_market_edge_study_outputs(repo_root),
    )
    module_status_rows.append(market_edge_status)
    _, nightly_decision_status = run_optional_analysis_block(
        "project_nightly_decision",
        lambda: build_nightly_decision_outputs(repo_root),
    )
    module_status_rows.append(nightly_decision_status)
    latest_verification_by_city = select_operational_verification_by_city(verification_rows)
    watchlist_rows = build_city_watchlist_rows(
        action_rows=action_rows,
        reliability_rows=city_reliability_rows,
        latest_verification_by_city=latest_verification_by_city,
        upgrade_rows=upgrade_rows,
        runtime_snapshot=runtime_snapshot,
    )
    source_alert_rows = build_source_alert_rows(
        watchlist_rows=watchlist_rows,
        calibration_overconfident_rows=calibration_result.get("city_level_confidence_drift") or [],
    )
    speci_auto_pilot_rows = build_speci_auto_pilot_rows(
        runtime_snapshot=runtime_snapshot,
        alerts_path=repo_root / "runtime/polymeteo_minute_alerts.jsonl",
        watchlist_rows=watchlist_rows,
        city_reliability_rows=city_reliability_rows,
        ltac_speci_archive_path=repo_root / "data/ltac/raw/ltac_noaa_global_hourly_2023-04-16_2026-04-15.json",
    )
    scenario_rows = build_verification_scenario_rows(
        verification_rows=verification_rows,
        watchlist_rows=watchlist_rows,
        speci_auto_rows=speci_auto_pilot_rows,
    )
    stress_rows = build_source_stress_rows(
        watchlist_rows=watchlist_rows,
        readiness=activation_readiness,
        verification_rows=verification_rows,
    )
    trade_eligibility_rows = build_trade_eligibility_rules(
        watchlist_rows=watchlist_rows,
        readiness=activation_readiness,
    )
    stage_progress_rows = build_stage_progress_rows(
        readiness=activation_readiness,
        verification_rows=verification_rows,
    )
    p0_decision_rows = build_p0_decision_rows(
        watchlist_rows=watchlist_rows,
        city_reliability_rows=city_reliability_rows,
        speci_auto_rows=speci_auto_pilot_rows,
        readiness=activation_readiness,
    )
    speci_auto_success_metrics = build_speci_auto_success_metrics(speci_auto_pilot_rows)
    closeout_audit_rows = load_closeout_audit_rows()
    closeout_audit_summary_rows = build_closeout_audit_summary_rows(closeout_audit_rows)
    p0_nowcast_rows = build_p0_nowcast_focus_rows(verification_rows)
    local_source_conflict_rows = build_local_source_conflict_rows(verification_rows)
    peak_timing_rows = build_peak_timing_focus_rows(verification_rows)
    threshold_policy_outputs, threshold_policy_status = run_optional_analysis_block(
        "project_threshold_policy",
        lambda: build_threshold_positioning_outputs(repo_root),
    )
    module_status_rows.append(threshold_policy_status)
    guardrail_outputs, guardrail_status = run_optional_analysis_block(
        "project_shadow_action_guardrails",
        lambda: build_guardrail_outputs(repo_root),
    )
    module_status_rows.append(guardrail_status)
    ecmwf_ai_outputs = build_ecmwf_ai_benchmark_outputs(repo_root)
    ecmwf_ai_deepening_outputs = build_ecmwf_ai_deepening_outputs(repo_root)
    shadow_outputs, shadow_status = run_optional_analysis_block(
        "project_shadow_challenger",
        lambda: build_shadow_challenger_outputs(repo_root),
    )
    module_status_rows.append(shadow_status)
    decision_lab_outputs, decision_lab_status = run_optional_analysis_block(
        "decision_lab",
        lambda: build_decision_lab_outputs(repo_root),
    )
    module_status_rows.append(decision_lab_status)
    temperature_truth_outputs, temperature_truth_status = run_optional_analysis_block(
        "project_temperature_truth",
        lambda: {
            "trade_feed_payload": load_trade_feed(),
        },
    )
    module_status_rows.append(temperature_truth_status)
    trade_feed_payload = temperature_truth_outputs.get("trade_feed_payload") or load_trade_feed()
    temperature_truth_rows = build_temperature_truth_rows(trade_feed_payload)
    temperature_regression_rows = build_temperature_regression_rows(temperature_truth_rows)
    temperature_safety_rows = build_temperature_safety_rows(temperature_truth_rows)
    model_signal_rows = build_model_signal_rows(trade_feed_payload)
    hot_market_rows = build_hot_market_rows(trade_feed_payload)
    range_hint_rows = build_range_hint_rows(trade_feed_payload)
    historical_hint_rows = build_historical_hint_rows(trade_feed_payload)
    odds_reliability_rows = build_odds_reliability_rows(trade_feed_payload)
    settlement_verification_rows = build_settlement_verification_rows(trade_feed_payload)
    support_maturity_rows = build_support_maturity_rows(
        runtime_snapshot=runtime_snapshot,
        watchlist_rows=watchlist_rows,
    )
    nightly_system_case_rows = build_nightly_system_case_rows(
        repo_root=repo_root,
        trade_feed_payload=trade_feed_payload,
        verification_rows=verification_rows,
        support_maturity_rows=support_maturity_rows,
    )
    fix_next_city_rows = build_fix_next_city_rows(
        repo_root=repo_root,
        trade_feed_payload=trade_feed_payload,
    )
    active_trading_rows = build_active_trading_rows(
        repo_root=repo_root,
        trade_feed_payload=trade_feed_payload,
        verification_rows=verification_rows,
        support_maturity_rows=support_maturity_rows,
    )
    backtest_guard_outputs, backtest_guard_status = run_optional_analysis_block(
        "project_backtest_runtime_guard",
        lambda: build_backtest_runtime_guard_outputs(repo_root),
    )
    module_status_rows.append(backtest_guard_status)
    backtest_operations_outputs, backtest_operations_status = run_optional_analysis_block(
        "project_backtest_operations",
        lambda: build_backtest_operations_outputs(repo_root),
    )
    module_status_rows.append(backtest_operations_status)
    city_promotion_outputs, city_promotion_status = run_optional_analysis_block(
        "project_city_promotion_engine",
        lambda: build_city_promotion_outputs(repo_root),
    )
    module_status_rows.append(city_promotion_status)
    operator_dashboard_outputs, operator_dashboard_status = run_optional_analysis_block(
        "project_operator_dashboard",
        lambda: build_operator_dashboard_outputs(repo_root),
    )
    module_status_rows.append(operator_dashboard_status)
    settlement_intelligence_outputs, settlement_intelligence_status = run_optional_analysis_block(
        "project_settlement_intelligence",
        lambda: build_settlement_intelligence_outputs(repo_root),
    )
    module_status_rows.append(settlement_intelligence_status)
    trading_console_outputs, trading_console_status = run_optional_analysis_block(
        "project_trading_console",
        lambda: build_trading_console_outputs(repo_root),
    )
    module_status_rows.append(trading_console_status)
    operator_console_product_outputs, operator_console_product_status = run_optional_analysis_block(
        "project_operator_console_product",
        lambda: build_operator_console_product_outputs(repo_root),
    )
    module_status_rows.append(operator_console_product_status)
    llbg_quality_pack_outputs, llbg_quality_pack_status = run_optional_analysis_block(
        "project_llbg_nightly_quality_pack",
        lambda: build_llbg_nightly_quality_pack_outputs(repo_root),
    )
    module_status_rows.append(llbg_quality_pack_status)
    llbg_autonomous_watch_outputs, llbg_autonomous_watch_status = run_optional_analysis_block(
        "project_llbg_autonomous_watch",
        lambda: build_llbg_autonomous_watch_outputs(repo_root),
    )
    module_status_rows.append(llbg_autonomous_watch_status)
    green_cities_outputs, green_cities_status = run_optional_analysis_block(
        "project_green_cities_night_sweep",
        lambda: build_green_cities_night_sweep_outputs(repo_root),
    )
    module_status_rows.append(green_cities_status)
    night_paris_outputs, night_paris_status = run_optional_analysis_block(
        "project_night_paris_quality_pack",
        lambda: build_night_paris_quality_pack_outputs(repo_root),
    )
    module_status_rows.append(night_paris_status)
    paris_tmin_outputs, paris_tmin_status = run_optional_analysis_block(
        "project_paris_tmin_market",
        lambda: write_paris_tmin_market_outputs(repo_root),
    )
    module_status_rows.append(paris_tmin_status)
    paris_tmin_settlement_outputs, paris_tmin_settlement_status = run_optional_analysis_block(
        "project_paris_tmin_settlement_verification",
        lambda: write_paris_tmin_settlement_verification_outputs(repo_root),
    )
    module_status_rows.append(paris_tmin_settlement_status)
    paris_tmin_forecast_outputs, paris_tmin_forecast_status = run_optional_analysis_block(
        "project_paris_tmin_forecast_calibration",
        lambda: write_paris_tmin_forecast_calibration_outputs(repo_root),
    )
    module_status_rows.append(paris_tmin_forecast_status)
    paris_tmin_market_intelligence_outputs, paris_tmin_market_intelligence_status = run_optional_analysis_block(
        "project_paris_tmin_market_intelligence",
        lambda: write_paris_tmin_market_intelligence_outputs(repo_root),
    )
    module_status_rows.append(paris_tmin_market_intelligence_status)

    write_csv(repo_root / BACKTEST_SUMMARY_CSV_PATH, backtest_rows)
    write_csv(repo_root / CITY_RELIABILITY_CSV_PATH, city_reliability_rows)
    write_csv(repo_root / CANDIDATE_MATRIX_CSV_PATH, pilot_rows)
    write_csv(repo_root / UPGRADE_MATRIX_V2_CSV_PATH, upgrade_rows)
    write_csv(repo_root / VERIFICATION_COMPLETENESS_CSV_PATH, completeness_rows)
    write_csv(repo_root / SOURCE_VERIFICATION_DAILY_TREND_CSV_PATH, daily_trend_rows)
    write_csv(repo_root / SOURCE_VERIFICATION_GRADE_DAILY_CSV_PATH, grade_distribution_daily_rows)
    write_csv(repo_root / SOURCE_SPARSE_FIELD_MONITOR_CSV_PATH, sparse_field_rows)
    write_csv(repo_root / SOURCE_CITY_SUPPORT_TREND_CSV_PATH, city_support_trend_rows)
    write_csv(repo_root / SOURCE_CALIBRATION_MOVEMENT_CSV_PATH, calibration_movement_rows)
    write_csv(repo_root / CONFIDENCE_CALIBRATION_SUMMARY_CSV_PATH, calibration_result.get("summary_rows") or [])
    write_csv(repo_root / CONFIDENCE_CALIBRATION_V3_PREVIEW_CSV_PATH, calibration_v3_preview.get("preview_rows") or [])
    write_csv(repo_root / SOURCE_REGIME_RELIABILITY_CSV_PATH, source_regime_rows)
    write_csv(repo_root / CITY_REGIME_RELIABILITY_CSV_PATH, city_regime_rows)
    write_csv(repo_root / SOURCE_ALERTS_DAILY_CSV_PATH, source_alert_rows)
    write_csv(repo_root / CITY_WATCHLIST_CSV_PATH, watchlist_rows)
    write_csv(repo_root / SOURCE_PILOT_EVALUATION_CSV_PATH, pilot_focus_rows)
    write_csv(repo_root / SOURCE_SPECI_AUTO_PILOT_CSV_PATH, speci_auto_pilot_rows)
    write_csv(repo_root / CONFIDENCE_ACTIVATION_READINESS_CSV_PATH, activation_readiness.get("readiness_rows") or [])
    write_csv(repo_root / VERIFICATION_SCENARIO_MATRIX_CSV_PATH, scenario_rows)
    write_csv(repo_root / SOURCE_STRESS_TEST_MATRIX_CSV_PATH, stress_rows)
    write_csv(repo_root / P0_CITY_PRIORITY_TABLE_CSV_PATH, p0_decision_rows)
    write_csv(repo_root / SPECI_AUTO_SUCCESS_METRICS_CSV_PATH, speci_auto_success_metrics)
    write_csv(repo_root / TRADE_ELIGIBILITY_RULES_CSV_PATH, trade_eligibility_rows)
    write_csv(repo_root / STAGE_PROGRESS_MATRIX_CSV_PATH, stage_progress_rows)
    write_csv(repo_root / SOURCE_CLOSEOUT_AUDIT_SUMMARY_CSV_PATH, closeout_audit_summary_rows)
    write_csv(repo_root / P0_NOWCAST_VERIFICATION_CSV_PATH, p0_nowcast_rows)
    write_csv(repo_root / LOCAL_SOURCE_CONFLICT_CSV_PATH, local_source_conflict_rows)
    write_csv(repo_root / PEAK_TIMING_VERIFICATION_CSV_PATH, peak_timing_rows)
    write_csv(repo_root / TEMPERATURE_TRUTH_CONTRACT_MATRIX_PATH, temperature_truth_rows)
    write_csv(repo_root / HARD_MAX_ALERT_CASES_PATH, temperature_truth_rows)
    write_csv(repo_root / SETTLEMENT_ALIGNMENT_CSV_PATH, temperature_truth_rows)
    write_csv(repo_root / TEMPERATURE_DECISION_LADDER_CSV_PATH, temperature_truth_rows)
    write_csv(repo_root / TEMPERATURE_REGRESSION_AUDIT_CSV_PATH, temperature_regression_rows)
    write_csv(repo_root / TEMPERATURE_SAFETY_DASHBOARD_CSV_PATH, temperature_safety_rows)
    write_csv(repo_root / MODEL_SIGNAL_LAYER_CSV_PATH, model_signal_rows)
    write_csv(repo_root / HOT_MARKET_CITY_MAP_CSV_PATH, hot_market_rows)
    write_csv(repo_root / RANGE_HINT_LAYER_CSV_PATH, range_hint_rows)
    write_csv(repo_root / HISTORICAL_HINT_CASES_CSV_PATH, historical_hint_rows)
    write_nightly_cases_csv(repo_root / NIGHTLY_CASES_CSV_PATH, nightly_system_case_rows)
    write_fix_next_city_latency_csv(repo_root / FIX_NEXT_CITIES_LATENCY_CSV_PATH, fix_next_city_rows)
    write_active_trading_truth_alignment_csv(
        repo_root / ACTIVE_TRADING_TRUTH_ALIGNMENT_CSV_PATH,
        active_trading_rows,
    )
    write_active_trading_action_plan_csv(
        repo_root / ACTIVE_TRADING_ACTION_PLAN_CSV_PATH,
        active_trading_rows,
    )

    report_text = build_daily_source_report(
        runtime_snapshot=runtime_snapshot,
        verification_rows=verification_rows,
        completeness_rows=completeness_rows,
        calibration=calibration_result,
        watchlist_rows=watchlist_rows,
        action_rows=action_rows,
        source_candidates=pilot_rows,
    )
    report_path = repo_root / DAILY_REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_text, encoding="utf-8")

    completeness_report_text = build_verification_completeness_report(
        verification_rows=verification_rows,
        completeness_rows=completeness_rows,
        grade_rows=grade_rows,
    )
    completeness_report_path = repo_root / VERIFICATION_COMPLETENESS_REPORT_PATH
    completeness_report_path.write_text(completeness_report_text, encoding="utf-8")

    calibration_report_text = build_confidence_calibration_report(calibration_result)
    calibration_report_path = repo_root / CONFIDENCE_CALIBRATION_REPORT_PATH
    calibration_report_path.write_text(calibration_report_text, encoding="utf-8")
    calibration_v3_report_text = render_confidence_calibration_v3_preview(calibration_v3_preview)
    calibration_v3_report_path = repo_root / CONFIDENCE_CALIBRATION_V3_PREVIEW_REPORT_PATH
    calibration_v3_report_path.write_text(calibration_v3_report_text, encoding="utf-8")

    monitor_report_text = build_live_verification_monitor_report(
        daily_trend_rows=daily_trend_rows,
        sparse_field_rows=sparse_field_rows,
        grade_distribution_rows=grade_distribution_daily_rows,
        city_support_rows=city_support_trend_rows,
        calibration_trend_rows=calibration_movement_rows,
    )
    monitor_report_path = repo_root / SOURCE_LIVE_VERIFICATION_MONITOR_PATH
    monitor_report_path.write_text(monitor_report_text, encoding="utf-8")

    speci_auto_report_text = render_speci_auto_pilot_report(speci_auto_pilot_rows)
    speci_auto_report_path = repo_root / SOURCE_SPECI_AUTO_PILOT_REPORT_PATH
    speci_auto_report_path.write_text(speci_auto_report_text, encoding="utf-8")

    (repo_root / TEMPERATURE_TRUTH_CONTRACT_PATH).write_text(
        render_temperature_truth_contract_report(temperature_truth_rows),
        encoding="utf-8",
    )
    (repo_root / SETTLEMENT_ALIGNMENT_REPORT_PATH).write_text(
        render_settlement_alignment_report(temperature_truth_rows),
        encoding="utf-8",
    )
    (repo_root / HARD_MAX_ALERT_ALIGNMENT_PATH).write_text(
        render_hard_max_alert_alignment_report(temperature_truth_rows),
        encoding="utf-8",
    )
    (repo_root / TEMPERATURE_DECISION_LADDER_PATH).write_text(
        render_temperature_decision_ladder_report(temperature_truth_rows),
        encoding="utf-8",
    )
    (repo_root / TEMPERATURE_REGRESSION_AUDIT_PATH).write_text(
        render_temperature_regression_audit_report(temperature_regression_rows),
        encoding="utf-8",
    )
    (repo_root / NIGHTLY_TEMPERATURE_QUALITY_REPORT_PATH).write_text(
        render_nightly_temperature_quality_report(temperature_truth_rows, temperature_regression_rows),
        encoding="utf-8",
    )
    (repo_root / TEMPERATURE_ROLE_SPLIT_PATH).write_text(
        render_temperature_role_split_report(),
        encoding="utf-8",
    )
    (repo_root / TEMPERATURE_SAFETY_DASHBOARD_PATH).write_text(
        render_temperature_safety_dashboard(temperature_safety_rows),
        encoding="utf-8",
    )
    (repo_root / MODEL_SIGNAL_LAYER_PATH).write_text(
        render_model_signal_layer_report(model_signal_rows),
        encoding="utf-8",
    )
    (repo_root / MODEL_AGREEMENT_AUDIT_PATH).write_text(
        render_model_agreement_audit(model_signal_rows),
        encoding="utf-8",
    )
    (repo_root / HOT_MARKET_ALERT_DESIGN_PATH).write_text(
        render_hot_market_alert_design(hot_market_rows),
        encoding="utf-8",
    )
    (repo_root / PRECONFIRMATION_RULES_PATH).write_text(
        render_preconfirmation_rules(hot_market_rows),
        encoding="utf-8",
    )
    (repo_root / ALERT_LATENCY_AUDIT_PATH).write_text(
        render_alert_latency_audit(hot_market_rows),
        encoding="utf-8",
    )
    (repo_root / RANGE_HINT_LAYER_PATH).write_text(
        render_range_hint_layer_report(range_hint_rows),
        encoding="utf-8",
    )
    (repo_root / LADDERING_CASES_PATH).write_text(
        render_laddering_cases(range_hint_rows),
        encoding="utf-8",
    )
    (repo_root / HISTORICAL_HINT_CALIBRATION_PATH).write_text(
        render_historical_hint_calibration_report(historical_hint_rows),
        encoding="utf-8",
    )
    (repo_root / CITY_HIST_PATTERN_MAP_PATH).write_text(
        render_city_hist_pattern_map(historical_hint_rows),
        encoding="utf-8",
    )
    (repo_root / BACKTEST_SUPPORT_AUDIT_PATH).write_text(
        render_backtest_support_audit(historical_hint_rows),
        encoding="utf-8",
    )
    (repo_root / ODDS_RELIABILITY_AUDIT_PATH).write_text(
        render_odds_reliability_audit(odds_reliability_rows, runtime_snapshot),
        encoding="utf-8",
    )
    (repo_root / SETTLEMENT_VERIFICATION_AUDIT_PATH).write_text(
        render_settlement_verification_audit(settlement_verification_rows),
        encoding="utf-8",
    )
    (repo_root / SUPPORT_MATURITY_MAP_PATH).write_text(
        render_support_maturity_map(support_maturity_rows),
        encoding="utf-8",
    )
    (repo_root / SOURCE_HEALTH_UPGRADE_PLAN_PATH).write_text(
        render_source_health_upgrade_plan(
            odds_rows=odds_reliability_rows,
            settlement_rows=settlement_verification_rows,
            maturity_rows=support_maturity_rows,
        ),
        encoding="utf-8",
    )
    (repo_root / NIGHTLY_LATENCY_AUDIT_PATH).write_text(
        render_nightly_latency_audit(nightly_system_case_rows),
        encoding="utf-8",
    )
    (repo_root / NIGHTLY_TRUTH_DIVERGENCE_PATH).write_text(
        render_nightly_truth_divergence(nightly_system_case_rows),
        encoding="utf-8",
    )
    (repo_root / NIGHTLY_SUPPORT_NOISE_PATH).write_text(
        render_nightly_support_noise(nightly_system_case_rows),
        encoding="utf-8",
    )
    (repo_root / NIGHTLY_ALERT_TIMING_PATH).write_text(
        render_nightly_alert_timing(nightly_system_case_rows),
        encoding="utf-8",
    )
    (repo_root / NIGHTLY_SYSTEM_SUMMARY_PATH).write_text(
        render_nightly_system_summary(nightly_system_case_rows),
        encoding="utf-8",
    )
    (repo_root / FIX_NEXT_CITIES_EVIDENCE_PATH).write_text(
        render_fix_next_cities_evidence(fix_next_city_rows),
        encoding="utf-8",
    )
    (repo_root / FIX_NEXT_CITY_TRANSITIONS_PATH).write_text(
        render_fix_next_city_transitions(fix_next_city_rows),
        encoding="utf-8",
    )
    (repo_root / FIX_NEXT_CITY_ACTIONS_PATH).write_text(
        render_fix_next_city_actions(fix_next_city_rows),
        encoding="utf-8",
    )
    (repo_root / ACTIVE_TRADING_WATCHLIST_PATH).write_text(
        render_active_trading_watchlist(active_trading_rows),
        encoding="utf-8",
    )
    (repo_root / ACTIVE_TRADING_ALERT_TIMING_PATH).write_text(
        render_active_trading_alert_timing(active_trading_rows),
        encoding="utf-8",
    )
    (repo_root / ACTIVE_TRADING_SUPPORT_NOISE_PATH).write_text(
        render_active_trading_support_noise(active_trading_rows),
        encoding="utf-8",
    )
    (repo_root / ACTIVE_TRADING_STATUS_PATH).write_text(
        render_active_trading_status(active_trading_rows),
        encoding="utf-8",
    )
    (repo_root / ACTIVE_TRADING_ACTION_PLAN_PATH).write_text(
        render_active_trading_action_plan(active_trading_rows),
        encoding="utf-8",
    )
    final_card_flow_outputs = build_final_card_flow_outputs(repo_root)

    activation_criteria_text = render_confidence_activation_criteria(activation_readiness)
    activation_criteria_path = repo_root / CONFIDENCE_ACTIVATION_CRITERIA_PATH
    activation_criteria_path.write_text(activation_criteria_text, encoding="utf-8")

    rollout_plan_text = render_confidence_rollout_plan(activation_readiness)
    rollout_plan_path = repo_root / CONFIDENCE_ACTIVATION_ROLLOUT_PLAN_PATH
    rollout_plan_path.write_text(rollout_plan_text, encoding="utf-8")

    style_guide_text = render_operator_brief_style_guide()
    style_guide_path = repo_root / OPERATOR_BRIEF_STYLE_GUIDE_PATH
    style_guide_path.write_text(style_guide_text, encoding="utf-8")

    scenario_library_text = render_verification_scenario_library(scenario_rows)
    scenario_library_path = repo_root / VERIFICATION_SCENARIO_LIBRARY_PATH
    scenario_library_path.write_text(scenario_library_text, encoding="utf-8")

    stress_report_text = render_source_stress_report(stress_rows)
    stress_report_path = repo_root / SOURCE_STRESS_TEST_REPORT_PATH
    stress_report_path.write_text(stress_report_text, encoding="utf-8")

    p0_dossiers_text = render_p0_city_dossiers(p0_decision_rows)
    p0_dossiers_path = repo_root / P0_CITY_DOSSIERS_PATH
    p0_dossiers_path.write_text(p0_dossiers_text, encoding="utf-8")

    closeout_audit_report_text = render_closeout_audit_report(closeout_audit_rows)
    closeout_audit_report_path = repo_root / SOURCE_CLOSEOUT_AUDIT_REPORT_PATH
    closeout_audit_report_path.write_text(closeout_audit_report_text, encoding="utf-8")

    p0_nowcast_report_text = render_p0_nowcast_focus_report(p0_nowcast_rows)
    p0_nowcast_report_path = repo_root / P0_NOWCAST_VERIFICATION_REPORT_PATH
    p0_nowcast_report_path.write_text(p0_nowcast_report_text, encoding="utf-8")

    local_source_conflict_report_text = render_local_source_conflict_report(local_source_conflict_rows)
    local_source_conflict_report_path = repo_root / LOCAL_SOURCE_CONFLICT_REPORT_PATH
    local_source_conflict_report_path.write_text(local_source_conflict_report_text, encoding="utf-8")

    peak_timing_report_text = render_peak_timing_focus_report(peak_timing_rows)
    peak_timing_report_path = repo_root / PEAK_TIMING_VERIFICATION_REPORT_PATH
    peak_timing_report_path.write_text(peak_timing_report_text, encoding="utf-8")

    speci_auto_reeval_text = render_speci_auto_reeval_plan(speci_auto_pilot_rows)
    speci_auto_reeval_path = repo_root / SPECI_AUTO_REEVAL_PLAN_PATH
    speci_auto_reeval_path.write_text(speci_auto_reeval_text, encoding="utf-8")

    polymarket_framework_text = render_polymarket_readiness_framework(
        trade_rules=trade_eligibility_rows,
        watchlist_rows=watchlist_rows,
        readiness=activation_readiness,
    )
    polymarket_framework_path = repo_root / POLYMARKET_READINESS_FRAMEWORK_PATH
    polymarket_framework_path.write_text(polymarket_framework_text, encoding="utf-8")

    trade_no_go_text = render_trade_no_go_conditions(trade_eligibility_rows)
    trade_no_go_path = repo_root / TRADE_NO_GO_CONDITIONS_PATH
    trade_no_go_path.write_text(trade_no_go_text, encoding="utf-8")

    evidence_roadmap_text = render_evidence_maturity_roadmap(stage_progress_rows)
    evidence_roadmap_path = repo_root / EVIDENCE_MATURITY_ROADMAP_PATH
    evidence_roadmap_path.write_text(evidence_roadmap_text, encoding="utf-8")
    nightly_integration_changelog_path = repo_root / NIGHTLY_INTEGRATION_CHANGELOG_PATH
    nightly_integration_changelog_path.write_text(
        render_nightly_integration_changelog(module_status_rows),
        encoding="utf-8",
    )

    expected_artifacts = build_expected_artifacts(repo_root, locals())
    integrity_rows = build_nightly_artifact_integrity_rows(expected_artifacts)
    write_csv(repo_root / NIGHTLY_ARTIFACT_INTEGRITY_CSV_PATH, integrity_rows)
    summary_status = "ok" if all(row["status"] == "ok" for row in integrity_rows) else "incomplete"
    nightly_report_text = render_nightly_package_run_report(
        integrity_rows=integrity_rows,
        generation_time_utc=datetime.now(timezone.utc).isoformat(),
        summary_status=summary_status,
    )
    nightly_report_path = repo_root / NIGHTLY_PACKAGE_RUN_REPORT_PATH
    nightly_report_path.write_text(nightly_report_text, encoding="utf-8")
    nightly_monitoring_outputs = write_nightly_monitoring_outputs(
        repo_root=repo_root,
        module_status_rows=module_status_rows,
        integrity_rows=integrity_rows,
        summary_status=summary_status,
    )

    return build_upgrade_result_paths(repo_root=repo_root, ctx=locals())


def main() -> None:
    result = run_upgrade_package(REPO_ROOT)
    print_upgrade_result_paths(result)


if __name__ == "__main__":
    main()

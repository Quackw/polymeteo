from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: canonical nightly orchestrator for the repo-wide analysis contour.
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Callable, Dict, Iterable, List, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_backtest_verification import (
    SOURCE_VERIFICATION_FILE,
    append_source_verification_row,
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
from project_source_verification import build_historical_source_verification_row
from scripts.build_final_card_flow_audit import build_final_card_flow_outputs
from scripts.build_source_freshness_reports import (
    SOURCE_SPECS as FRESHNESS_SOURCE_SPECS,
    build_local_signal_rows,
    derive_row_for_spec,
    read_runtime_sources,
    write_freshness_sla_spec,
    write_runtime_report,
    write_source_health_policy,
)
from scripts.polymeteo_backtest_post_analysis import (
    load_daily_stats,
    load_intraday_snapshots,
    load_station_thresholds,
    metric_or_blank,
    write_csv,
    join_station_day_data,
)
from scripts.polymeteo_source_action_plan import run_action_plan
from scripts.polymeteo_source_live_pipeline_debug import main as run_live_pipeline_debug
from scripts.polymeteo_source_reliability_diagnostics import run_diagnostics
from scripts.polymeteo_temperature_calibration_analysis import load_station_peak_hours


BACKTEST_SUMMARY_CSV_PATH = Path("reports/analysis/source_backtest_summary.csv")
CITY_RELIABILITY_CSV_PATH = Path("reports/analysis/source_city_reliability.csv")
CANDIDATE_MATRIX_CSV_PATH = Path("reports/analysis/source_candidate_matrix.csv")
UPGRADE_MATRIX_V2_CSV_PATH = Path("reports/analysis/source_upgrade_matrix_v2.csv")
DAILY_REPORT_PATH = Path("reports/analysis/source_quality_daily_report.md")
VERIFICATION_COMPLETENESS_CSV_PATH = Path("reports/analysis/source_verification_completeness.csv")
VERIFICATION_COMPLETENESS_REPORT_PATH = Path("reports/analysis/source_verification_completeness_report.md")
CONFIDENCE_CALIBRATION_SUMMARY_CSV_PATH = Path("reports/analysis/confidence_calibration_summary.csv")
CONFIDENCE_CALIBRATION_REPORT_PATH = Path("reports/analysis/confidence_calibration_report.md")
SOURCE_REGIME_RELIABILITY_CSV_PATH = Path("reports/analysis/source_regime_reliability.csv")
CITY_REGIME_RELIABILITY_CSV_PATH = Path("reports/analysis/city_regime_reliability.csv")
SOURCE_ALERTS_DAILY_CSV_PATH = Path("reports/analysis/source_alerts_daily.csv")
CITY_WATCHLIST_CSV_PATH = Path("reports/analysis/source_city_watchlist.csv")
SOURCE_PILOT_EVALUATION_CSV_PATH = Path("reports/analysis/source_pilot_evaluation.csv")
SOURCE_VERIFICATION_DAILY_TREND_CSV_PATH = Path("reports/analysis/source_verification_daily_trend.csv")
SOURCE_VERIFICATION_GRADE_DAILY_CSV_PATH = Path("reports/analysis/source_verification_grade_daily.csv")
SOURCE_SPARSE_FIELD_MONITOR_CSV_PATH = Path("reports/analysis/source_sparse_field_monitor.csv")
SOURCE_CITY_SUPPORT_TREND_CSV_PATH = Path("reports/analysis/source_city_support_trend.csv")
SOURCE_CALIBRATION_MOVEMENT_CSV_PATH = Path("reports/analysis/source_calibration_movement.csv")
SOURCE_LIVE_VERIFICATION_MONITOR_PATH = Path("reports/analysis/source_live_verification_monitor.md")
SOURCE_SPECI_AUTO_PILOT_CSV_PATH = Path("reports/analysis/source_speci_auto_pilot.csv")
SOURCE_SPECI_AUTO_PILOT_REPORT_PATH = Path("reports/analysis/source_speci_auto_pilot.md")
CONFIDENCE_CALIBRATION_V3_PREVIEW_CSV_PATH = Path("reports/analysis/confidence_calibration_v3_preview.csv")
CONFIDENCE_CALIBRATION_V3_PREVIEW_REPORT_PATH = Path("reports/analysis/confidence_calibration_v3_preview.md")
CONFIDENCE_ACTIVATION_CRITERIA_PATH = Path("reports/analysis/confidence_calibration_activation_criteria.md")
CONFIDENCE_ACTIVATION_ROLLOUT_PLAN_PATH = Path("reports/analysis/confidence_calibration_rollout_plan.md")
CONFIDENCE_ACTIVATION_READINESS_CSV_PATH = Path("reports/analysis/confidence_activation_readiness.csv")
OPERATOR_BRIEF_STYLE_GUIDE_PATH = Path("reports/analysis/operator_brief_style_guide.md")
P0_CITY_DOSSIERS_PATH = Path("reports/analysis/p0_city_dossiers.md")
P0_CITY_PRIORITY_TABLE_CSV_PATH = Path("reports/analysis/p0_city_priority_table.csv")
SPECI_AUTO_SUCCESS_METRICS_CSV_PATH = Path("reports/analysis/source_speci_auto_success_metrics.csv")
SPECI_AUTO_REEVAL_PLAN_PATH = Path("reports/analysis/source_speci_auto_reeval_plan.md")
NIGHTLY_PACKAGE_RUN_REPORT_PATH = Path("reports/analysis/nightly_package_run_report.md")
NIGHTLY_ARTIFACT_INTEGRITY_CSV_PATH = Path("reports/analysis/nightly_artifact_integrity_check.csv")
VERIFICATION_SCENARIO_LIBRARY_PATH = Path("reports/analysis/verification_scenario_library.md")
VERIFICATION_SCENARIO_MATRIX_CSV_PATH = Path("reports/analysis/verification_scenario_matrix.csv")
SOURCE_STRESS_TEST_REPORT_PATH = Path("reports/analysis/source_stress_test_report.md")
SOURCE_STRESS_TEST_MATRIX_CSV_PATH = Path("reports/analysis/source_stress_test_matrix.csv")
POLYMARKET_READINESS_FRAMEWORK_PATH = Path("reports/analysis/polymarket_readiness_framework.md")
TRADE_ELIGIBILITY_RULES_CSV_PATH = Path("reports/analysis/trade_eligibility_rules.csv")
TRADE_NO_GO_CONDITIONS_PATH = Path("reports/analysis/trade_no_go_conditions.md")
EVIDENCE_MATURITY_ROADMAP_PATH = Path("reports/analysis/evidence_maturity_roadmap.md")
STAGE_PROGRESS_MATRIX_CSV_PATH = Path("reports/analysis/stage_progress_matrix.csv")
SOURCE_CLOSEOUT_AUDIT_REPORT_PATH = Path("reports/analysis/source_closeout_audit_report.md")
SOURCE_CLOSEOUT_AUDIT_SUMMARY_CSV_PATH = Path("reports/analysis/source_closeout_audit_summary.csv")
P0_NOWCAST_VERIFICATION_REPORT_PATH = Path("reports/analysis/p0_nowcast_verification_report.md")
P0_NOWCAST_VERIFICATION_CSV_PATH = Path("reports/analysis/p0_nowcast_verification_summary.csv")
LOCAL_SOURCE_CONFLICT_REPORT_PATH = Path("reports/analysis/source_local_conflict_report.md")
LOCAL_SOURCE_CONFLICT_CSV_PATH = Path("reports/analysis/source_local_conflict_summary.csv")
PEAK_TIMING_VERIFICATION_REPORT_PATH = Path("reports/analysis/peak_timing_verification_report.md")
PEAK_TIMING_VERIFICATION_CSV_PATH = Path("reports/analysis/peak_timing_verification_summary.csv")
THRESHOLD_POSITIONING_POLICY_PATH = Path("reports/analysis/threshold_positioning_policy.md")
THRESHOLD_POSITIONING_MATRIX_CSV_PATH = Path("reports/analysis/threshold_positioning_matrix.csv")
CURRENT_POSITIONING_MATRIX_CSV_PATH = Path("reports/analysis/current_positioning_matrix.csv")
CONSERVATIVE_MODE_POLICY_PATH = Path("reports/analysis/conservative_mode_policy.md")
SHADOW_ACTION_GUARDRAILS_PATH = Path("reports/analysis/shadow_action_guardrails.md")
DECISION_GATE_SPEC_PATH = Path("reports/analysis/decision_gate_spec.md")
PROMOTION_CRITERIA_MATRIX_CSV_PATH = Path("reports/analysis/promotion_criteria_matrix.csv")
SHADOW_MODE_POLICY_PATH = Path("reports/analysis/shadow_mode_policy.md")
CANARY_ENTRY_CONDITIONS_PATH = Path("reports/analysis/canary_entry_conditions.md")
BLOCKED_ACTION_LOG_CSV_PATH = Path("reports/analysis/blocked_action_log.csv")
ECMWF_AI_BENCHMARK_SPEC_PATH = Path("reports/analysis/ecmwf_ai_benchmark_spec.md")
ECMWF_AIFS_SINGLE_COMPARISON_CSV_PATH = Path("reports/analysis/ecmwf_aifs_single_comparison.csv")
ECMWF_AIFS_ENS_COMPARISON_CSV_PATH = Path("reports/analysis/ecmwf_aifs_ens_comparison.csv")
ECMWF_AI_VS_INTERNAL_LEADLAG_PATH = Path("reports/analysis/ecmwf_ai_vs_internal_leadlag.md")
ECMWF_AI_STATION_MATRIX_CSV_PATH = Path("reports/analysis/ecmwf_ai_station_matrix.csv")
ECMWF_AI_SHADOW_REPORT_PATH = Path("reports/analysis/ecmwf_ai_shadow_report.md")
ECMWF_AI_INTEGRATION_NOTES_PATH = Path("reports/analysis/ecmwf_ai_integration_notes.md")
ECMWF_BENCHMARK_DEEPENING_SPEC_PATH = Path("reports/analysis/ecmwf_benchmark_deepening_spec.md")
ECMWF_ENS_COVERAGE_REPORT_PATH = Path("reports/analysis/ecmwf_ens_coverage_report.csv")
ECMWF_REGIME_SCORECARDS_PATH = Path("reports/analysis/ecmwf_regime_scorecards.csv")
ECMWF_CALIBRATION_REPORT_PATH = Path("reports/analysis/ecmwf_calibration_report.md")
ECMWF_LEADLAG_DEEP_DIVE_PATH = Path("reports/analysis/ecmwf_leadlag_deep_dive.md")
ECMWF_DECISION_USEFULNESS_MATRIX_PATH = Path("reports/analysis/ecmwf_decision_usefulness_matrix.csv")
ECMWF_DEEPENING_SHADOW_REPORT_PATH = Path("reports/analysis/ecmwf_deepening_shadow_report.md")
SOURCE_HEALTH_TABLE_MD_PATH = Path("reports/analysis/source_health_table.md")
SOURCE_HEALTH_TABLE_CSV_PATH = Path("reports/analysis/source_health_table.csv")
SOURCE_FRESHNESS_MATRIX_CSV_PATH = Path("reports/analysis/source_freshness_matrix.csv")
SOURCE_HEALTH_POLICY_PATH = Path("reports/analysis/source_health_policy.md")
FRESHNESS_SLA_SPEC_PATH = Path("reports/analysis/freshness_sla_spec.md")
RUNTIME_SOURCE_STATUS_REPORT_PATH = Path("reports/analysis/runtime_source_status_report.md")
MARKET_REPRICING_TIMELINE_CSV_PATH = Path("reports/analysis/market_repricing_timeline.csv")
MARKET_REACTION_ANALYSIS_PATH = Path("reports/analysis/market_reaction_analysis.md")
SIGNAL_VS_MARKET_LEADLAG_PATH = Path("reports/analysis/signal_vs_market_leadlag.md")
REPRICING_CASEBOOK_PATH = Path("reports/analysis/repricing_casebook.md")
SIGNAL_QUALITY_AUDIT_PATH = Path("reports/analysis/signal_quality_audit.md")
SIGNAL_QUALITY_RANKING_CSV_PATH = Path("reports/analysis/signal_quality_ranking.csv")
SIGNAL_QUALITY_METRICS_CSV_PATH = Path("reports/analysis/signal_quality_metrics.csv")
SIGNAL_QUALITY_CITY_MATRIX_CSV_PATH = Path("reports/analysis/signal_quality_city_matrix.csv")
MARKET_EDGE_TIMELINE_CSV_PATH = Path("reports/analysis/market_edge_timeline.csv")
MARKET_EDGE_CITY_REGIME_MATRIX_CSV_PATH = Path("reports/analysis/market_edge_city_regime_matrix.csv")
MARKET_EDGE_FIVE_MINUTE_WINDOWS_CSV_PATH = Path("reports/analysis/market_edge_five_minute_windows.csv")
LEAD_LAG_MARKET_EDGE_STUDY_PATH = Path("reports/analysis/lead_lag_market_edge_study.md")
NIGHTLY_WEATHER_EDGE_BRIEF_PATH = Path("reports/analysis/nightly_weather_edge_brief.md")
NIGHTLY_ACTION_MAP_CSV_PATH = Path("reports/analysis/nightly_action_map.csv")
CITY_STATUS_MATRIX_CSV_PATH = Path("reports/analysis/city_status_matrix.csv")
MORNING_EXEC_SUMMARY_PATH = Path("reports/analysis/morning_exec_summary.md")
SHADOW_METRICS_CSV_PATH = Path("reports/analysis/shadow_metrics.csv")
SHADOW_EVALUATION_REPORT_PATH = Path("reports/analysis/shadow_evaluation_report.md")
DECISION_LAB_OUTPUT_CSV_PATH = Path("reports/analysis/decision_lab_output.csv")
DECISION_LAB_REPORT_PATH = Path("reports/analysis/decision_lab_report.md")
NIGHTLY_INTEGRATION_CHANGELOG_PATH = Path("reports/analysis/nightly_integration_changelog.md")
TEMPERATURE_TRUTH_CONTRACT_PATH = Path("reports/analysis/temperature_truth_contract.md")
TEMPERATURE_TRUTH_CONTRACT_MATRIX_PATH = Path("reports/analysis/temperature_truth_contract_matrix.csv")
HARD_MAX_ALERT_ALIGNMENT_PATH = Path("reports/analysis/hard_max_alert_alignment.md")
HARD_MAX_ALERT_CASES_PATH = Path("reports/analysis/hard_max_alert_cases.csv")
SETTLEMENT_ALIGNMENT_REPORT_PATH = Path("reports/analysis/settlement_alignment_report.md")
SETTLEMENT_ALIGNMENT_CSV_PATH = Path("reports/analysis/settlement_alignment.csv")
TEMPERATURE_DECISION_LADDER_PATH = Path("reports/analysis/temperature_decision_ladder.md")
TEMPERATURE_DECISION_LADDER_CSV_PATH = Path("reports/analysis/temperature_decision_ladder.csv")
TEMPERATURE_REGRESSION_AUDIT_PATH = Path("reports/analysis/temperature_regression_audit.md")
TEMPERATURE_REGRESSION_AUDIT_CSV_PATH = Path("reports/analysis/temperature_regression_audit.csv")
NIGHTLY_TEMPERATURE_QUALITY_REPORT_PATH = Path("reports/analysis/nightly_temperature_quality_report.md")
TEMPERATURE_ROLE_SPLIT_PATH = Path("reports/analysis/temperature_role_split.md")
TEMPERATURE_SAFETY_DASHBOARD_PATH = Path("reports/analysis/temperature_safety_dashboard.md")
TEMPERATURE_SAFETY_DASHBOARD_CSV_PATH = Path("reports/analysis/temperature_safety_dashboard.csv")
MODEL_SIGNAL_LAYER_PATH = Path("reports/analysis/model_signal_layer.md")
MODEL_SIGNAL_LAYER_CSV_PATH = Path("reports/analysis/model_signal_layer.csv")
MODEL_AGREEMENT_AUDIT_PATH = Path("reports/analysis/model_agreement_audit.md")
HOT_MARKET_ALERT_DESIGN_PATH = Path("reports/analysis/hot_market_alert_design.md")
HOT_MARKET_CITY_MAP_CSV_PATH = Path("reports/analysis/hot_market_city_map.csv")
PRECONFIRMATION_RULES_PATH = Path("reports/analysis/preconfirmation_rules.md")
ALERT_LATENCY_AUDIT_PATH = Path("reports/analysis/alert_latency_audit.md")
RANGE_HINT_LAYER_PATH = Path("reports/analysis/range_hint_layer.md")
RANGE_HINT_LAYER_CSV_PATH = Path("reports/analysis/range_hint_layer.csv")
LADDERING_CASES_PATH = Path("reports/analysis/laddering_cases.md")
HISTORICAL_HINT_CALIBRATION_PATH = Path("reports/analysis/historical_hint_calibration.md")
HISTORICAL_HINT_CASES_CSV_PATH = Path("reports/analysis/historical_hint_cases.csv")
CITY_HIST_PATTERN_MAP_PATH = Path("reports/analysis/city_hist_pattern_map.md")
BACKTEST_SUPPORT_AUDIT_PATH = Path("reports/analysis/backtest_support_audit.md")
ODDS_RELIABILITY_AUDIT_PATH = Path("reports/analysis/odds_reliability_audit.md")
SETTLEMENT_VERIFICATION_AUDIT_PATH = Path("reports/analysis/settlement_verification_audit.md")
SUPPORT_MATURITY_MAP_PATH = Path("reports/analysis/support_maturity_map.md")
SOURCE_HEALTH_UPGRADE_PLAN_PATH = Path("reports/analysis/source_health_upgrade_plan.md")
NIGHTLY_LATENCY_AUDIT_PATH = Path("reports/analysis/nightly_latency_audit.md")
NIGHTLY_TRUTH_DIVERGENCE_PATH = Path("reports/analysis/nightly_truth_divergence.md")
NIGHTLY_SUPPORT_NOISE_PATH = Path("reports/analysis/nightly_support_noise.md")
NIGHTLY_ALERT_TIMING_PATH = Path("reports/analysis/nightly_alert_timing.md")
NIGHTLY_SYSTEM_SUMMARY_PATH = Path("reports/analysis/nightly_system_summary.md")
NIGHTLY_CASES_CSV_PATH = Path("reports/analysis/nightly_cases.csv")
FINAL_CARD_FLOW_PATH = Path("reports/analysis/final_card_flow.md")
FINAL_CARD_FLOW_MATRIX_CSV_PATH = Path("reports/analysis/final_card_flow_matrix.csv")
ROLLOUT_CHECKLIST_PATH = Path("reports/analysis/rollout_checklist.md")
ROLLOUT_GATE_DECISIONS_PATH = Path("reports/analysis/rollout_gate_decisions.md")
FIX_NEXT_CITIES_EVIDENCE_PATH = Path("reports/analysis/fix_next_cities_evidence.md")
FIX_NEXT_CITIES_LATENCY_CSV_PATH = Path("reports/analysis/fix_next_cities_latency.csv")
FIX_NEXT_CITY_TRANSITIONS_PATH = Path("reports/analysis/fix_next_city_transitions.md")
FIX_NEXT_CITY_ACTIONS_PATH = Path("reports/analysis/fix_next_city_actions.md")
ACTIVE_TRADING_WATCHLIST_PATH = Path("reports/analysis/active_trading_watchlist.md")
ACTIVE_TRADING_TRUTH_ALIGNMENT_CSV_PATH = Path("reports/analysis/active_trading_truth_alignment.csv")
ACTIVE_TRADING_ALERT_TIMING_PATH = Path("reports/analysis/active_trading_alert_timing.md")
ACTIVE_TRADING_SUPPORT_NOISE_PATH = Path("reports/analysis/active_trading_support_noise.md")
ACTIVE_TRADING_STATUS_PATH = Path("reports/analysis/active_trading_status.md")
ACTIVE_TRADING_ACTION_PLAN_PATH = Path("reports/analysis/active_trading_action_plan.md")
ACTIVE_TRADING_ACTION_PLAN_CSV_PATH = Path("reports/analysis/active_trading_action_plan.csv")
BACKTEST_RUNTIME_GUARD_PATH = Path("reports/analysis/backtest_runtime_guard.md")
BACKTEST_RUNTIME_GUARD_CSV_PATH = Path("reports/analysis/backtest_runtime_guard.csv")
BACKTEST_RUNTIME_GUARD_JSON_PATH = Path("runtime/backtest_runtime_guard.json")
BACKTEST_OPERATIONS_REPORT_PATH = Path("reports/analysis/backtest_operations_plan.md")
BACKTEST_LINEAGE_CSV_PATH = Path("reports/analysis/backtest_lineage_audit.csv")
BACKTEST_CLOSEOUT_ACCUMULATOR_CSV_PATH = Path("reports/analysis/backtest_closeout_accumulator.csv")
BACKTEST_PROMOTION_CRITERIA_CSV_PATH = Path("reports/analysis/backtest_promotion_criteria.csv")
BACKTEST_CITY_DASHBOARD_CSV_PATH = Path("reports/analysis/backtest_city_dashboard.csv")
BACKTEST_CLOSEOUT_ACCUMULATOR_JSON_PATH = Path("runtime/backtest_closeout_accumulator.json")
PROMOTION_ENGINE_SPEC_PATH = Path("reports/analysis/promotion_engine_spec.md")
CITY_PROMOTION_MATRIX_PATH = Path("reports/analysis/city_promotion_matrix.csv")
PROMOTION_THRESHOLDS_PATH = Path("reports/analysis/promotion_thresholds.md")
CITY_UPGRADE_BLOCKERS_PATH = Path("reports/analysis/city_upgrade_blockers.md")
OPERATOR_DASHBOARD_SPEC_PATH = Path("reports/analysis/operator_dashboard_spec.md")
OPERATOR_CITY_PANEL_PATH = Path("reports/analysis/operator_city_panel.csv")
OPERATOR_PRIORITY_QUEUE_PATH = Path("reports/analysis/operator_priority_queue.md")
SYSTEM_HEALTH_SURFACE_PATH = Path("reports/analysis/system_health_surface.md")
SETTLEMENT_INTELLIGENCE_MAP_PATH = Path("reports/analysis/settlement_intelligence_map.md")
CITY_SETTLEMENT_PROFILE_PATH = Path("reports/analysis/city_settlement_profile.csv")
MISMATCH_REGISTRY_V2_PATH = Path("reports/analysis/mismatch_registry_v2.md")
SETTLEMENT_RISK_BUCKETS_PATH = Path("reports/analysis/settlement_risk_buckets.md")
TRADING_CONSOLE_SPEC_PATH = Path("reports/analysis/trading_console_spec.md")
TRADING_CONSOLE_CITY_MATRIX_PATH = Path("reports/analysis/trading_console_city_matrix.csv")
OPERATOR_RECOMMENDATION_SURFACE_PATH = Path("reports/analysis/operator_recommendation_surface.md")
TRADING_PRIORITY_BOARD_PATH = Path("reports/analysis/trading_priority_board.md")
OPERATOR_CONSOLE_DAILY_SUMMARY_PATH = Path("reports/analysis/operator_console_daily_summary.md")
CITY_EDGE_RANKING_PATH = Path("reports/analysis/city_edge_ranking.csv")
TREND_CHANGE_LOG_PATH = Path("reports/analysis/trend_change_log.md")
REPAIR_QUEUE_PATH = Path("reports/analysis/repair_queue.md")
WHY_NOT_TRADE_REASONS_PATH = Path("reports/analysis/why_not_trade_reasons.csv")
OPERATOR_CONSOLE_STATE_PATH = Path("runtime/operator_console_state.json")


CITY_UPGRADE_CANDIDATE = {
    "RJTT": {"additional_source": "higher-frequency airport obs", "verification_test": "closeout/peak timing vs standard METAR", "priority": "P0"},
    "ZSPD": {"additional_source": "radar precipitation nowcast", "verification_test": "rain arrival timing and nowcast false alarms", "priority": "P0"},
    "UUWW": {"additional_source": "higher-frequency airport obs", "verification_test": "stale-METAR reduction and nowcast false alarms", "priority": "P0"},
    "EFHK": {"additional_source": "satellite cloud/heating enhancement", "verification_test": "spread-sensitive Tmax error on morning-build days", "priority": "P1"},
    "LTFM": {"additional_source": "radar precipitation nowcast", "verification_test": "rain/convective timing hit rate", "priority": "P0"},
    "EGLC": {"additional_source": "higher-frequency airport obs", "verification_test": "PWS/nearby conflict resolution on closeout", "priority": "P0"},
    "LTAC": {"additional_source": "radar + lightning pilot", "verification_test": "convective timing hit rate with history-weighted mode intact", "priority": "P0"},
    "LLBG": {"additional_source": "higher-frequency airport obs", "verification_test": "PWS/nearby support validation and local-heat false positives", "priority": "P0"},
    "LEMD": {"additional_source": "none yet", "verification_test": "first verify WU before expanding sources", "priority": "P1"},
    "LFPG": {"additional_source": "none yet", "verification_test": "first verify WU before expanding sources", "priority": "P1"},
    "EHAM": {"additional_source": "none yet", "verification_test": "first verify WU/TAF support", "priority": "P1"},
    "EPWA": {"additional_source": "none yet", "verification_test": "first verify WU/nowcast support", "priority": "P1"},
    "EDDM": {"additional_source": "none yet", "verification_test": "first verify WU support before any expansion", "priority": "P1"},
}


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def _pct(value):
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


def load_json_file(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def run_optional_analysis_block(
    block_name: str,
    builder: Callable[[], Dict[str, object]],
) -> Tuple[Dict[str, object], Dict[str, object]]:
    try:
        outputs = builder() or {}
        artifact_paths = [str(value) for value in outputs.values() if isinstance(value, Path)]
        return outputs, {
            "block_name": block_name,
            "status": "ok",
            "artifact_count": len(artifact_paths),
            "artifacts": ", ".join(Path(path).name for path in artifact_paths[:8]),
            "notes": "",
        }
    except Exception as exc:
        return {}, {
            "block_name": block_name,
            "status": "failed",
            "artifact_count": 0,
            "artifacts": "",
            "notes": f"{type(exc).__name__}: {exc}",
        }


def build_source_freshness_outputs(repo_root: Path, runtime_snapshot: Dict[str, object]) -> Dict[str, Path]:
    canonical_day_state = repo_root / "data" / "day_state.json"
    day_state = load_json_file(canonical_day_state if canonical_day_state.exists() else repo_root / "day_state.json")
    local_rows = build_local_signal_rows(day_state)
    runtime_sources = read_runtime_sources(runtime_snapshot)
    matrix_rows = [derive_row_for_spec(spec, runtime_sources, day_state, local_rows) for spec in FRESHNESS_SOURCE_SPECS]

    write_csv(repo_root / SOURCE_FRESHNESS_MATRIX_CSV_PATH, matrix_rows)
    write_source_health_policy(repo_root / SOURCE_HEALTH_POLICY_PATH)
    write_freshness_sla_spec(repo_root / FRESHNESS_SLA_SPEC_PATH)
    write_runtime_report(repo_root / RUNTIME_SOURCE_STATUS_REPORT_PATH, runtime_snapshot, matrix_rows, local_rows)
    return {
        "source_freshness_matrix": repo_root / SOURCE_FRESHNESS_MATRIX_CSV_PATH,
        "source_health_policy": repo_root / SOURCE_HEALTH_POLICY_PATH,
        "freshness_sla_spec": repo_root / FRESHNESS_SLA_SPEC_PATH,
        "runtime_source_status_report": repo_root / RUNTIME_SOURCE_STATUS_REPORT_PATH,
    }


def render_nightly_integration_changelog(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Nightly integration changelog",
        "",
        "This file records which canonical-analysis blocks are wired into the canonical nightly contour and whether they completed in the current run.",
        "",
        "| Block | Status | Artifacts | Notes |",
        "| --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {block_name} | {status} | {artifact_count} | {notes} |".format(
                block_name=row.get("block_name") or "",
                status=row.get("status") or "",
                artifact_count=row.get("artifact_count") or 0,
                notes=row.get("notes") or row.get("artifacts") or "",
            )
        )
    return "\n".join(lines) + "\n"


def ensure_backfilled_verification_rows(repo_root: Path) -> Dict[str, int]:
    thresholds = load_station_thresholds(repo_root)
    city_lookup = {icao: icao for icao in thresholds}
    snapshot_rows = load_intraday_snapshots(repo_root)
    daily_rows = load_daily_stats(repo_root, city_lookup, thresholds)
    _, station_day_rows = join_station_day_data(snapshot_rows, daily_rows, thresholds)
    peak_hours = load_station_peak_hours(repo_root)
    existing_rows = load_source_verification_rows()
    existing_ids = {str(row.get("row_id")) for row in existing_rows if row.get("row_id")}

    appended = 0
    for row in station_day_rows:
        verification_row = build_historical_source_verification_row(
            row,
            peak_local=peak_hours.get(str(row.get("icao") or "")),
        )
        row_id = f"backfill:{verification_row.get('date_local')}:{verification_row.get('icao')}:{verification_row.get('issued_at_utc')}"
        if row_id in existing_ids:
            continue
        verification_row["row_id"] = row_id
        append_source_verification_row(verification_row, path=SOURCE_VERIFICATION_FILE)
        existing_ids.add(row_id)
        appended += 1
    return {
        "existing_before": len(existing_rows),
        "appended": appended,
        "total_after": len(existing_ids),
    }


def build_city_reliability_rows(action_rows: Sequence[Dict], reliability_diagnostics: Dict[str, Dict]) -> List[Dict]:
    rows = []
    for action in action_rows:
        reliability = reliability_diagnostics.get(action["icao"], {})
        rows.append(
            {
                "icao": action["icao"],
                "city": action["city"],
                "priority": action["severity"],
                "weak_source": action["weak_source"],
                "secondary_weak_source": action["secondary_weak_source"],
                "evidence_status": action["evidence_status"],
                "verification_rows": reliability.get("sample_size") or action.get("verification_rows"),
                "usable_verified_sample_size": reliability.get("usable_verified_sample_size"),
                "reliability_score": reliability.get("reliability_score"),
                "reliability_bucket": reliability.get("reliability_bucket"),
                "weak_sample_flag": reliability.get("weak_sample_flag"),
                "reliability_caution": reliability.get("reliability_caution"),
                "approx_rate_band_95": reliability.get("approx_rate_band_95"),
                "stale_metar_rate": reliability.get("stale_metar_rate", action.get("stale_metar_rate")),
                "taf_support_rate": reliability.get("taf_support_rate"),
                "wu_support_rate": reliability.get("wu_support_rate"),
                "pws_support_rate": reliability.get("pws_support_rate"),
                "nowcast_false_alarm_rate": reliability.get("nowcast_false_alarm_rate"),
                "false_upside_after_closeout_rate": reliability.get("false_upside_after_closeout_rate"),
                "quality_note": action.get("quality_note"),
            }
        )
    return rows


def build_confidence_calibration_report(calibration_result: Dict[str, object]) -> str:
    overall = calibration_result.get("overall") or {}
    return "\n".join(
        [
            "# Confidence calibration report",
            "",
            "## Executive summary",
            f"- Calibration-evaluable rows: **{overall.get('row_count', 0)}**.",
            f"- Excluded rows (weak grade / warmup / missing confidence): **{overall.get('excluded_row_count', 0)}**.",
            f"- Average confidence shift: **{metric_or_blank(overall.get('avg_confidence_shift'), 2)}**.",
            f"- Overconfidence: **{_pct(overall.get('overconfidence_rate_before')) or 'n/a'} -> {_pct(overall.get('overconfidence_rate_after')) or 'n/a'}**.",
            f"- Underconfidence: **{_pct(overall.get('underconfidence_rate_before')) or 'n/a'} -> {_pct(overall.get('underconfidence_rate_after')) or 'n/a'}**.",
            "",
            "## Mean confidence by error bucket",
            render_table(
                ["Error bucket", "Sample", "Caution", "Mean conf before", "Mean conf after", "Mean error"],
                [
                    [
                        row["segment_value"],
                        row["sample_size"],
                        row["reliability_caution"],
                        metric_or_blank(row.get("mean_confidence_before"), 2),
                        metric_or_blank(row.get("mean_confidence_after"), 2),
                        metric_or_blank(row.get("mean_realized_error"), 2),
                    ]
                    for row in calibration_result.get("mean_confidence_by_error_bucket") or []
                ],
            ),
            "",
            "## City confidence drift",
            render_table(
                ["ICAO", "Sample", "Shift", "Overconf before", "Overconf after", "Weak sample"],
                [
                    [
                        row["segment_value"],
                        row["sample_size"],
                        metric_or_blank(row.get("avg_confidence_shift"), 2),
                        _pct(row.get("overconfidence_rate_before")),
                        _pct(row.get("overconfidence_rate_after")),
                        row["weak_sample_flag"],
                    ]
                    for row in calibration_result.get("city_level_confidence_drift") or []
                ],
            ),
            "",
            "## Regime confidence drift",
            render_table(
                ["Regime", "Sample", "Shift", "Overconf before", "Overconf after", "Weak sample"],
                [
                    [
                        row["segment_value"],
                        row["sample_size"],
                        metric_or_blank(row.get("avg_confidence_shift"), 2),
                        _pct(row.get("overconfidence_rate_before")),
                        _pct(row.get("overconfidence_rate_after")),
                        row["weak_sample_flag"],
                    ]
                    for row in calibration_result.get("regime_level_confidence_drift") or []
                ],
            ),
            "",
            "## Calibration rule",
            "- `D/F` verification rows are excluded from primary calibration evidence.",
        ]
    ) + "\n"


def build_upgrade_matrix_v2(action_rows: Sequence[Dict]) -> List[Dict]:
    rows = []
    for action in action_rows:
        candidate = CITY_UPGRADE_CANDIDATE.get(action["icao"], {"additional_source": "none yet", "verification_test": "keep collecting verification rows", "priority": action["severity"]})
        rows.append(
            {
                "icao": action["icao"],
                "city": action["city"],
                "current_weakness": action["failure_type"],
                "source_fix_needed": action["fix_first"],
                "additional_source_needed": candidate["additional_source"],
                "verification_test": candidate["verification_test"],
                "priority": candidate["priority"],
                "decision_layer": action["decision_layer"],
            }
        )
    return rows


def flatten_backtest_suite(suite: Dict[str, object]) -> List[Dict]:
    rows = []
    summary = dict(suite.get("summary") or {})
    rows.append({"scope": "overall", "segment": "all", "segment_value": "all", **summary})
    rows.extend(suite.get("city_day_backtest") or [])
    rows.extend(suite.get("source_backtest") or [])
    rows.extend(suite.get("regime_backtest") or [])
    calibration = dict(suite.get("confidence_calibration_comparison") or {})
    rows.append(
        {
            "scope": "confidence_calibration",
            "segment": "before_after",
            "segment_value": "source_aware_adjustment",
            "row_count": calibration.get("row_count"),
            "avg_confidence_shift": calibration.get("avg_confidence_shift"),
            "overconfidence_rate_before": calibration.get("overconfidence_rate_before"),
            "overconfidence_rate_after": calibration.get("overconfidence_rate_after"),
            "underconfidence_rate_before": calibration.get("underconfidence_rate_before"),
            "underconfidence_rate_after": calibration.get("underconfidence_rate_after"),
        }
    )
    return rows


def build_daily_report(
    *,
    backfill_info: Dict[str, int],
    diagnostics_result: Dict[str, object],
    action_result: Dict[str, object],
    verification_rows: Sequence[Dict],
    suite: Dict[str, object],
    city_reliability_rows: Sequence[Dict],
    upgrade_rows: Sequence[Dict],
) -> str:
    calibration = suite.get("confidence_calibration_comparison") or {}
    top_p0 = [row["icao"] for row in action_result["action_rows"] if row["severity"] == "P0"]
    verified_top = sorted(
        city_reliability_rows,
        key=lambda item: (item.get("reliability_score") is None, -(item.get("reliability_score") or 0.0)),
    )[:5]
    lines = [
        "# Source quality daily report",
        "",
        "## Executive summary",
        f"- Verification rows currently stored: **{len(verification_rows)}**.",
        f"- Historical backfill appended this run: **{backfill_info['appended']}** rows.",
        f"- Highest-priority cities remain: **{', '.join(top_p0)}**.",
        f"- Confidence calibration comparison currently shows `overconfidence_rate` **{_pct(calibration.get('overconfidence_rate_before')) or 'n/a'} -> {_pct(calibration.get('overconfidence_rate_after')) or 'n/a'}**.",
        "",
        "## Verified reliability leaders / laggards",
        render_table(
            ["ICAO", "Weak source", "Reliability", "Bucket", "TAF support", "WU support", "False upside"],
            [
                [
                    row["icao"],
                    row["weak_source"],
                    metric_or_blank(row.get("reliability_score"), 2),
                    row.get("reliability_bucket"),
                    _pct(row.get("taf_support_rate")),
                    _pct(row.get("wu_support_rate")),
                    _pct(row.get("false_upside_after_closeout_rate")),
                ]
                for row in verified_top
            ],
        ),
        "",
        "## Source expansion recommendation snapshot",
        render_table(
            ["Source", "Recommendation", "Priority", "Expected uplift", "Best use case"],
            [
                [
                    row["source_name"],
                    row["recommendation"],
                    row["priority"],
                    row["expected_uplift"],
                    row["best_use_case"],
                ]
                for row in SOURCE_CANDIDATES
            ],
        ),
        "",
        "## Upgrade matrix v2",
        render_table(
            ["ICAO", "Weakness", "Source fix", "Additional source", "Verification test", "Priority"],
            [
                [
                    row["icao"],
                    row["current_weakness"],
                    row["source_fix_needed"],
                    row["additional_source_needed"],
                    row["verification_test"],
                    row["priority"],
                ]
                for row in upgrade_rows
            ],
        ),
        "",
        "## What changed operationally",
        "- `source_qc_contract` is now richer and verification-ready.",
        "- Nightly verification row schema is unified for runtime and historical backfill.",
        "- A verification-aware source backtest suite now exists with city/source/regime slices and confidence before/after comparison.",
        "- Additional sources are now evaluated under the rule: no adoption without a verification method and uplift hypothesis.",
    ]
    return "\n".join(lines) + "\n"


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

    expected_artifacts = {
        "source_live_pipeline_debug_report": repo_root / debug_result["report_path"],
        "source_live_pipeline_diagnostics": repo_root / debug_result["diagnostics_path"],
        "source_live_row_path_matrix": repo_root / debug_result["path_matrix_path"],
        "source_quality_daily_report": report_path,
        "source_city_watchlist": repo_root / CITY_WATCHLIST_CSV_PATH,
        "source_alerts_daily": repo_root / SOURCE_ALERTS_DAILY_CSV_PATH,
        "source_verification_completeness_report": completeness_report_path,
        "confidence_calibration_report": calibration_report_path,
        "confidence_calibration_summary": repo_root / CONFIDENCE_CALIBRATION_SUMMARY_CSV_PATH,
        "confidence_calibration_v3_preview_report": calibration_v3_report_path,
        "confidence_calibration_v3_preview_csv": repo_root / CONFIDENCE_CALIBRATION_V3_PREVIEW_CSV_PATH,
        "confidence_calibration_activation_criteria": activation_criteria_path,
        "confidence_calibration_rollout_plan": rollout_plan_path,
        "confidence_activation_readiness": repo_root / CONFIDENCE_ACTIVATION_READINESS_CSV_PATH,
        "verification_scenario_library": scenario_library_path,
        "verification_scenario_matrix": repo_root / VERIFICATION_SCENARIO_MATRIX_CSV_PATH,
        "source_stress_test_report": stress_report_path,
        "source_stress_test_matrix": repo_root / SOURCE_STRESS_TEST_MATRIX_CSV_PATH,
        "operator_brief_style_guide": style_guide_path,
        "p0_city_dossiers": p0_dossiers_path,
        "p0_city_priority_table": repo_root / P0_CITY_PRIORITY_TABLE_CSV_PATH,
        "source_speci_auto_pilot": speci_auto_report_path,
        "source_speci_auto_success_metrics": repo_root / SPECI_AUTO_SUCCESS_METRICS_CSV_PATH,
        "source_speci_auto_reeval_plan": speci_auto_reeval_path,
        "polymarket_readiness_framework": polymarket_framework_path,
        "trade_eligibility_rules": repo_root / TRADE_ELIGIBILITY_RULES_CSV_PATH,
        "trade_no_go_conditions": trade_no_go_path,
        "evidence_maturity_roadmap": evidence_roadmap_path,
        "stage_progress_matrix": repo_root / STAGE_PROGRESS_MATRIX_CSV_PATH,
        "source_closeout_audit_report": closeout_audit_report_path,
        "source_closeout_audit_summary": repo_root / SOURCE_CLOSEOUT_AUDIT_SUMMARY_CSV_PATH,
        "p0_nowcast_verification_report": p0_nowcast_report_path,
        "p0_nowcast_verification_summary": repo_root / P0_NOWCAST_VERIFICATION_CSV_PATH,
        "source_local_conflict_report": local_source_conflict_report_path,
        "source_local_conflict_summary": repo_root / LOCAL_SOURCE_CONFLICT_CSV_PATH,
        "peak_timing_verification_report": peak_timing_report_path,
        "peak_timing_verification_summary": repo_root / PEAK_TIMING_VERIFICATION_CSV_PATH,
        "source_health_table_md": repo_root / SOURCE_HEALTH_TABLE_MD_PATH,
        "source_health_table_csv": repo_root / SOURCE_HEALTH_TABLE_CSV_PATH,
        "source_freshness_matrix": repo_root / SOURCE_FRESHNESS_MATRIX_CSV_PATH,
        "source_health_policy": repo_root / SOURCE_HEALTH_POLICY_PATH,
        "freshness_sla_spec": repo_root / FRESHNESS_SLA_SPEC_PATH,
        "runtime_source_status_report": repo_root / RUNTIME_SOURCE_STATUS_REPORT_PATH,
        "market_repricing_timeline": repo_root / MARKET_REPRICING_TIMELINE_CSV_PATH,
        "market_reaction_analysis": repo_root / MARKET_REACTION_ANALYSIS_PATH,
        "signal_vs_market_leadlag": repo_root / SIGNAL_VS_MARKET_LEADLAG_PATH,
        "repricing_casebook": repo_root / REPRICING_CASEBOOK_PATH,
        "signal_quality_audit": repo_root / SIGNAL_QUALITY_AUDIT_PATH,
        "signal_quality_ranking": repo_root / SIGNAL_QUALITY_RANKING_CSV_PATH,
        "signal_quality_metrics": repo_root / SIGNAL_QUALITY_METRICS_CSV_PATH,
        "signal_quality_city_matrix": repo_root / SIGNAL_QUALITY_CITY_MATRIX_CSV_PATH,
        "market_edge_timeline": repo_root / MARKET_EDGE_TIMELINE_CSV_PATH,
        "market_edge_city_regime_matrix": repo_root / MARKET_EDGE_CITY_REGIME_MATRIX_CSV_PATH,
        "market_edge_five_minute_windows": repo_root / MARKET_EDGE_FIVE_MINUTE_WINDOWS_CSV_PATH,
        "lead_lag_market_edge_study": repo_root / LEAD_LAG_MARKET_EDGE_STUDY_PATH,
        "nightly_weather_edge_brief": repo_root / NIGHTLY_WEATHER_EDGE_BRIEF_PATH,
        "nightly_action_map": repo_root / NIGHTLY_ACTION_MAP_CSV_PATH,
        "city_status_matrix": repo_root / CITY_STATUS_MATRIX_CSV_PATH,
        "morning_exec_summary": repo_root / MORNING_EXEC_SUMMARY_PATH,
        "shadow_metrics": repo_root / SHADOW_METRICS_CSV_PATH,
        "shadow_evaluation_report": repo_root / SHADOW_EVALUATION_REPORT_PATH,
        "temperature_truth_contract": repo_root / TEMPERATURE_TRUTH_CONTRACT_PATH,
        "temperature_truth_contract_matrix": repo_root / TEMPERATURE_TRUTH_CONTRACT_MATRIX_PATH,
        "hard_max_alert_alignment": repo_root / HARD_MAX_ALERT_ALIGNMENT_PATH,
        "hard_max_alert_cases": repo_root / HARD_MAX_ALERT_CASES_PATH,
        "settlement_alignment_report": repo_root / SETTLEMENT_ALIGNMENT_REPORT_PATH,
        "settlement_alignment_csv": repo_root / SETTLEMENT_ALIGNMENT_CSV_PATH,
        "temperature_decision_ladder": repo_root / TEMPERATURE_DECISION_LADDER_PATH,
        "temperature_decision_ladder_csv": repo_root / TEMPERATURE_DECISION_LADDER_CSV_PATH,
        "temperature_regression_audit": repo_root / TEMPERATURE_REGRESSION_AUDIT_PATH,
        "temperature_regression_audit_csv": repo_root / TEMPERATURE_REGRESSION_AUDIT_CSV_PATH,
        "nightly_temperature_quality_report": repo_root / NIGHTLY_TEMPERATURE_QUALITY_REPORT_PATH,
        "temperature_role_split": repo_root / TEMPERATURE_ROLE_SPLIT_PATH,
        "temperature_safety_dashboard": repo_root / TEMPERATURE_SAFETY_DASHBOARD_PATH,
        "temperature_safety_dashboard_csv": repo_root / TEMPERATURE_SAFETY_DASHBOARD_CSV_PATH,
        "model_signal_layer": repo_root / MODEL_SIGNAL_LAYER_PATH,
        "model_signal_layer_csv": repo_root / MODEL_SIGNAL_LAYER_CSV_PATH,
        "model_agreement_audit": repo_root / MODEL_AGREEMENT_AUDIT_PATH,
        "hot_market_alert_design": repo_root / HOT_MARKET_ALERT_DESIGN_PATH,
        "hot_market_city_map": repo_root / HOT_MARKET_CITY_MAP_CSV_PATH,
        "preconfirmation_rules": repo_root / PRECONFIRMATION_RULES_PATH,
        "alert_latency_audit": repo_root / ALERT_LATENCY_AUDIT_PATH,
        "range_hint_layer": repo_root / RANGE_HINT_LAYER_PATH,
        "range_hint_layer_csv": repo_root / RANGE_HINT_LAYER_CSV_PATH,
        "laddering_cases": repo_root / LADDERING_CASES_PATH,
        "historical_hint_calibration": repo_root / HISTORICAL_HINT_CALIBRATION_PATH,
        "historical_hint_cases": repo_root / HISTORICAL_HINT_CASES_CSV_PATH,
        "city_hist_pattern_map": repo_root / CITY_HIST_PATTERN_MAP_PATH,
        "backtest_support_audit": repo_root / BACKTEST_SUPPORT_AUDIT_PATH,
        "odds_reliability_audit": repo_root / ODDS_RELIABILITY_AUDIT_PATH,
        "settlement_verification_audit": repo_root / SETTLEMENT_VERIFICATION_AUDIT_PATH,
        "support_maturity_map": repo_root / SUPPORT_MATURITY_MAP_PATH,
        "source_health_upgrade_plan": repo_root / SOURCE_HEALTH_UPGRADE_PLAN_PATH,
        "nightly_latency_audit": repo_root / NIGHTLY_LATENCY_AUDIT_PATH,
        "nightly_truth_divergence": repo_root / NIGHTLY_TRUTH_DIVERGENCE_PATH,
        "nightly_support_noise": repo_root / NIGHTLY_SUPPORT_NOISE_PATH,
        "nightly_alert_timing": repo_root / NIGHTLY_ALERT_TIMING_PATH,
        "nightly_system_summary": repo_root / NIGHTLY_SYSTEM_SUMMARY_PATH,
        "nightly_cases": repo_root / NIGHTLY_CASES_CSV_PATH,
        "fix_next_cities_evidence": repo_root / FIX_NEXT_CITIES_EVIDENCE_PATH,
        "fix_next_cities_latency": repo_root / FIX_NEXT_CITIES_LATENCY_CSV_PATH,
        "fix_next_city_transitions": repo_root / FIX_NEXT_CITY_TRANSITIONS_PATH,
        "fix_next_city_actions": repo_root / FIX_NEXT_CITY_ACTIONS_PATH,
        "active_trading_watchlist": repo_root / ACTIVE_TRADING_WATCHLIST_PATH,
        "active_trading_truth_alignment": repo_root / ACTIVE_TRADING_TRUTH_ALIGNMENT_CSV_PATH,
        "active_trading_alert_timing": repo_root / ACTIVE_TRADING_ALERT_TIMING_PATH,
        "active_trading_support_noise": repo_root / ACTIVE_TRADING_SUPPORT_NOISE_PATH,
        "active_trading_status": repo_root / ACTIVE_TRADING_STATUS_PATH,
        "active_trading_action_plan": repo_root / ACTIVE_TRADING_ACTION_PLAN_PATH,
        "active_trading_action_plan_csv": repo_root / ACTIVE_TRADING_ACTION_PLAN_CSV_PATH,
        "backtest_runtime_guard": repo_root / BACKTEST_RUNTIME_GUARD_PATH,
        "backtest_runtime_guard_csv": repo_root / BACKTEST_RUNTIME_GUARD_CSV_PATH,
        "backtest_runtime_guard_json": repo_root / BACKTEST_RUNTIME_GUARD_JSON_PATH,
        "backtest_operations_plan": repo_root / BACKTEST_OPERATIONS_REPORT_PATH,
        "backtest_lineage_audit": repo_root / BACKTEST_LINEAGE_CSV_PATH,
        "backtest_closeout_accumulator": repo_root / BACKTEST_CLOSEOUT_ACCUMULATOR_CSV_PATH,
        "backtest_promotion_criteria": repo_root / BACKTEST_PROMOTION_CRITERIA_CSV_PATH,
        "backtest_city_dashboard": repo_root / BACKTEST_CITY_DASHBOARD_CSV_PATH,
        "backtest_closeout_accumulator_json": repo_root / BACKTEST_CLOSEOUT_ACCUMULATOR_JSON_PATH,
        "promotion_engine_spec": repo_root / PROMOTION_ENGINE_SPEC_PATH,
        "city_promotion_matrix": repo_root / CITY_PROMOTION_MATRIX_PATH,
        "promotion_thresholds": repo_root / PROMOTION_THRESHOLDS_PATH,
        "city_upgrade_blockers": repo_root / CITY_UPGRADE_BLOCKERS_PATH,
        "operator_dashboard_spec": repo_root / OPERATOR_DASHBOARD_SPEC_PATH,
        "operator_city_panel": repo_root / OPERATOR_CITY_PANEL_PATH,
        "operator_priority_queue": repo_root / OPERATOR_PRIORITY_QUEUE_PATH,
        "system_health_surface": repo_root / SYSTEM_HEALTH_SURFACE_PATH,
        "settlement_intelligence_map": repo_root / SETTLEMENT_INTELLIGENCE_MAP_PATH,
        "city_settlement_profile": repo_root / CITY_SETTLEMENT_PROFILE_PATH,
        "mismatch_registry_v2": repo_root / MISMATCH_REGISTRY_V2_PATH,
        "settlement_risk_buckets": repo_root / SETTLEMENT_RISK_BUCKETS_PATH,
        "trading_console_spec": repo_root / TRADING_CONSOLE_SPEC_PATH,
        "trading_console_city_matrix": repo_root / TRADING_CONSOLE_CITY_MATRIX_PATH,
        "operator_recommendation_surface": repo_root / OPERATOR_RECOMMENDATION_SURFACE_PATH,
        "trading_priority_board": repo_root / TRADING_PRIORITY_BOARD_PATH,
        "operator_console_daily_summary": repo_root / OPERATOR_CONSOLE_DAILY_SUMMARY_PATH,
        "city_edge_ranking": repo_root / CITY_EDGE_RANKING_PATH,
        "trend_change_log": repo_root / TREND_CHANGE_LOG_PATH,
        "repair_queue": repo_root / REPAIR_QUEUE_PATH,
        "why_not_trade_reasons": repo_root / WHY_NOT_TRADE_REASONS_PATH,
        "operator_console_state": repo_root / OPERATOR_CONSOLE_STATE_PATH,
        "llbg_quality_pack": repo_root / LLBG_QUALITY_PACK_MD_PATH,
        "llbg_quality_pack_csv": repo_root / LLBG_QUALITY_PACK_CSV_PATH,
        "llbg_quality_pack_delta": repo_root / LLBG_QUALITY_PACK_DELTA_PATH,
        "llbg_quality_status_json": repo_root / LLBG_QUALITY_STATUS_JSON_PATH,
        "llbg_operator_card": repo_root / LLBG_OPERATOR_CARD_PATH,
        "llbg_autonomous_watch": repo_root / LLBG_AUTONOMOUS_WATCH_MD_PATH,
        "llbg_autonomous_watch_csv": repo_root / LLBG_AUTONOMOUS_WATCH_CSV_PATH,
        "llbg_bucket_policy_rank": repo_root / LLBG_BUCKET_POLICY_RANK_PATH,
        "llbg_source_trust_refresh": repo_root / LLBG_SOURCE_TRUST_REFRESH_PATH,
        "llbg_timing_lag_audit": repo_root / LLBG_TIMING_LAG_AUDIT_PATH,
        "llbg_consensus_refresh": repo_root / LLBG_CONSENSUS_REFRESH_PATH,
        "green_cities_status": repo_root / GREEN_CITIES_STATUS_MD_PATH,
        "green_cities_status_csv": repo_root / GREEN_CITIES_STATUS_CSV_PATH,
        "green_cities_drift": repo_root / GREEN_CITIES_DRIFT_CSV_PATH,
        "green_cities_support_readiness": repo_root / GREEN_CITIES_SUPPORT_READINESS_PATH,
        "green_cities_exceptions": repo_root / GREEN_CITIES_EXCEPTIONS_PATH,
        "night_paris_quality_pack": repo_root / NIGHT_PARIS_QUALITY_PACK_MD_PATH,
        "night_paris_quality_pack_csv": repo_root / NIGHT_PARIS_QUALITY_PACK_CSV_PATH,
        "night_paris_quality_delta": repo_root / NIGHT_PARIS_QUALITY_DELTA_PATH,
        "night_paris_quality_status_json": repo_root / NIGHT_PARIS_QUALITY_STATUS_JSON_PATH,
        "night_paris_operator_card": repo_root / NIGHT_PARIS_OPERATOR_CARD_PATH,
        "paris_tmin_archive": repo_root / PARIS_TMIN_ARCHIVE_PATH,
        "paris_tmin_archive_quality": repo_root / PARIS_TMIN_ARCHIVE_QUALITY_PATH,
        "paris_tmin_settlement_contract": repo_root / PARIS_TMIN_SETTLEMENT_CONTRACT_PATH,
        "paris_tmin_market_history": repo_root / PARIS_TMIN_MARKET_HISTORY_PATH,
        "paris_tmin_current_market_edge": repo_root / PARIS_TMIN_CURRENT_MARKET_EDGE_PATH,
        "paris_tmin_trading_rules": repo_root / PARIS_TMIN_TRADING_RULES_PATH,
        "paris_tmin_monitoring_loop": repo_root / PARIS_TMIN_MONITORING_LOOP_PATH,
        "paris_tmin_nightly_log": repo_root / PARIS_TMIN_NIGHTLY_LOG_PATH,
        "paris_tmin_closeout_log": repo_root / PARIS_TMIN_CLOSEOUT_LOG_PATH,
        "paris_tmin_settlement_verification": repo_root / PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH,
        "paris_tmin_settlement_verdict": repo_root / PARIS_TMIN_SETTLEMENT_VERDICT_PATH,
        "paris_tmin_model_calibration_matrix": repo_root / PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH,
        "paris_tmin_gfs_calibration": repo_root / PARIS_TMIN_GFS_CALIBRATION_PATH,
        "paris_tmin_ecmwf_calibration": repo_root / PARIS_TMIN_ECMWF_CALIBRATION_PATH,
        "paris_tmin_model_calibration_summary": repo_root / PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH,
        "paris_tmin_model_corrections": repo_root / PARIS_TMIN_MODEL_CORRECTIONS_PATH,
        "paris_tmin_model_decision": repo_root / PARIS_TMIN_MODEL_DECISION_PATH,
        "paris_tmin_market_odds_history": repo_root / PARIS_TMIN_MARKET_ODDS_HISTORY_PATH,
        "paris_tmin_market_bias_profile": repo_root / PARIS_TMIN_MARKET_BIAS_PROFILE_PATH,
        "paris_tmin_market_bias_summary": repo_root / PARIS_TMIN_MARKET_BIAS_SUMMARY_PATH,
        "paris_tmin_edge_patterns": repo_root / PARIS_TMIN_EDGE_PATTERNS_PATH,
        "paris_tmin_trading_rules_v2": repo_root / PARIS_TMIN_TRADING_RULES_V2_PATH,
        "paris_tmin_night_card_current": repo_root / PARIS_NIGHT_CARD_CURRENT_PATH,
        "paris_tmin_operational_verdict": repo_root / PARIS_TMIN_OPERATIONAL_VERDICT_PATH,
        "final_card_flow": repo_root / FINAL_CARD_FLOW_PATH,
        "final_card_flow_matrix": repo_root / FINAL_CARD_FLOW_MATRIX_CSV_PATH,
        "rollout_checklist": repo_root / ROLLOUT_CHECKLIST_PATH,
        "rollout_gate_decisions": repo_root / ROLLOUT_GATE_DECISIONS_PATH,
        "decision_lab_output": repo_root / DECISION_LAB_OUTPUT_CSV_PATH,
        "decision_lab_report": repo_root / DECISION_LAB_REPORT_PATH,
        "threshold_positioning_policy": repo_root / THRESHOLD_POSITIONING_POLICY_PATH,
        "threshold_positioning_matrix": repo_root / THRESHOLD_POSITIONING_MATRIX_CSV_PATH,
        "current_positioning_matrix": repo_root / CURRENT_POSITIONING_MATRIX_CSV_PATH,
        "conservative_mode_policy": repo_root / CONSERVATIVE_MODE_POLICY_PATH,
        "shadow_action_guardrails": repo_root / SHADOW_ACTION_GUARDRAILS_PATH,
        "decision_gate_spec": repo_root / DECISION_GATE_SPEC_PATH,
        "promotion_criteria_matrix": repo_root / PROMOTION_CRITERIA_MATRIX_CSV_PATH,
        "shadow_mode_policy": repo_root / SHADOW_MODE_POLICY_PATH,
        "canary_entry_conditions": repo_root / CANARY_ENTRY_CONDITIONS_PATH,
        "blocked_action_log": repo_root / BLOCKED_ACTION_LOG_CSV_PATH,
        "ecmwf_ai_benchmark_spec": repo_root / ECMWF_AI_BENCHMARK_SPEC_PATH,
        "ecmwf_aifs_single_comparison": repo_root / ECMWF_AIFS_SINGLE_COMPARISON_CSV_PATH,
        "ecmwf_aifs_ens_comparison": repo_root / ECMWF_AIFS_ENS_COMPARISON_CSV_PATH,
        "ecmwf_ai_vs_internal_leadlag": repo_root / ECMWF_AI_VS_INTERNAL_LEADLAG_PATH,
        "ecmwf_ai_station_matrix": repo_root / ECMWF_AI_STATION_MATRIX_CSV_PATH,
        "ecmwf_ai_shadow_report": repo_root / ECMWF_AI_SHADOW_REPORT_PATH,
        "ecmwf_ai_integration_notes": repo_root / ECMWF_AI_INTEGRATION_NOTES_PATH,
        "ecmwf_benchmark_deepening_spec": repo_root / ECMWF_BENCHMARK_DEEPENING_SPEC_PATH,
        "ecmwf_ens_coverage_report": repo_root / ECMWF_ENS_COVERAGE_REPORT_PATH,
        "ecmwf_regime_scorecards": repo_root / ECMWF_REGIME_SCORECARDS_PATH,
        "ecmwf_calibration_report": repo_root / ECMWF_CALIBRATION_REPORT_PATH,
        "ecmwf_leadlag_deep_dive": repo_root / ECMWF_LEADLAG_DEEP_DIVE_PATH,
        "ecmwf_decision_usefulness_matrix": repo_root / ECMWF_DECISION_USEFULNESS_MATRIX_PATH,
        "ecmwf_deepening_shadow_report": repo_root / ECMWF_DEEPENING_SHADOW_REPORT_PATH,
        "source_backtest_summary": repo_root / BACKTEST_SUMMARY_CSV_PATH,
        "source_city_reliability": repo_root / CITY_RELIABILITY_CSV_PATH,
        "source_regime_reliability": repo_root / SOURCE_REGIME_RELIABILITY_CSV_PATH,
        "city_regime_reliability": repo_root / CITY_REGIME_RELIABILITY_CSV_PATH,
        "source_candidate_matrix": repo_root / CANDIDATE_MATRIX_CSV_PATH,
        "source_upgrade_matrix_v2": repo_root / UPGRADE_MATRIX_V2_CSV_PATH,
        "source_live_verification_monitor": monitor_report_path,
        "nightly_integration_changelog": nightly_integration_changelog_path,
    }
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

    return {
        "debug_report_path": debug_result["report_path"],
        "debug_diagnostics_path": debug_result["diagnostics_path"],
        "debug_path_matrix_path": debug_result["path_matrix_path"],
        "backfill_info": backfill_info,
        "verification_rows": verification_rows,
        "suite": suite,
        "report_path": str(report_path),
        "backtest_summary_path": str(repo_root / BACKTEST_SUMMARY_CSV_PATH),
        "city_reliability_path": str(repo_root / CITY_RELIABILITY_CSV_PATH),
        "candidate_matrix_path": str(repo_root / CANDIDATE_MATRIX_CSV_PATH),
        "upgrade_matrix_path": str(repo_root / UPGRADE_MATRIX_V2_CSV_PATH),
        "verification_completeness_path": str(completeness_report_path),
        "confidence_calibration_path": str(calibration_report_path),
        "source_regime_reliability_path": str(repo_root / SOURCE_REGIME_RELIABILITY_CSV_PATH),
        "city_regime_reliability_path": str(repo_root / CITY_REGIME_RELIABILITY_CSV_PATH),
        "source_alerts_daily_path": str(repo_root / SOURCE_ALERTS_DAILY_CSV_PATH),
        "city_watchlist_path": str(repo_root / CITY_WATCHLIST_CSV_PATH),
        "source_pilot_evaluation_path": str(repo_root / SOURCE_PILOT_EVALUATION_CSV_PATH),
        "live_verification_monitor_path": str(monitor_report_path),
        "verification_daily_trend_path": str(repo_root / SOURCE_VERIFICATION_DAILY_TREND_CSV_PATH),
        "verification_grade_daily_path": str(repo_root / SOURCE_VERIFICATION_GRADE_DAILY_CSV_PATH),
        "sparse_field_monitor_path": str(repo_root / SOURCE_SPARSE_FIELD_MONITOR_CSV_PATH),
        "city_support_trend_path": str(repo_root / SOURCE_CITY_SUPPORT_TREND_CSV_PATH),
        "calibration_movement_path": str(repo_root / SOURCE_CALIBRATION_MOVEMENT_CSV_PATH),
        "speci_auto_pilot_path": str(speci_auto_report_path),
        "speci_auto_pilot_csv_path": str(repo_root / SOURCE_SPECI_AUTO_PILOT_CSV_PATH),
        "confidence_calibration_v3_preview_path": str(calibration_v3_report_path),
        "confidence_calibration_v3_preview_csv_path": str(repo_root / CONFIDENCE_CALIBRATION_V3_PREVIEW_CSV_PATH),
        "confidence_activation_criteria_path": str(activation_criteria_path),
        "confidence_rollout_plan_path": str(rollout_plan_path),
        "confidence_activation_readiness_csv_path": str(repo_root / CONFIDENCE_ACTIVATION_READINESS_CSV_PATH),
        "verification_scenario_library_path": str(scenario_library_path),
        "verification_scenario_matrix_path": str(repo_root / VERIFICATION_SCENARIO_MATRIX_CSV_PATH),
        "source_stress_test_report_path": str(stress_report_path),
        "source_stress_test_matrix_path": str(repo_root / SOURCE_STRESS_TEST_MATRIX_CSV_PATH),
        "operator_brief_style_guide_path": str(style_guide_path),
        "p0_city_dossiers_path": str(p0_dossiers_path),
        "p0_city_priority_table_path": str(repo_root / P0_CITY_PRIORITY_TABLE_CSV_PATH),
        "source_speci_auto_success_metrics_path": str(repo_root / SPECI_AUTO_SUCCESS_METRICS_CSV_PATH),
        "source_speci_auto_reeval_plan_path": str(speci_auto_reeval_path),
        "polymarket_readiness_framework_path": str(polymarket_framework_path),
        "trade_eligibility_rules_path": str(repo_root / TRADE_ELIGIBILITY_RULES_CSV_PATH),
        "trade_no_go_conditions_path": str(trade_no_go_path),
        "evidence_maturity_roadmap_path": str(evidence_roadmap_path),
        "stage_progress_matrix_path": str(repo_root / STAGE_PROGRESS_MATRIX_CSV_PATH),
        "source_closeout_audit_report_path": str(closeout_audit_report_path),
        "source_closeout_audit_summary_path": str(repo_root / SOURCE_CLOSEOUT_AUDIT_SUMMARY_CSV_PATH),
        "p0_nowcast_verification_report_path": str(p0_nowcast_report_path),
        "p0_nowcast_verification_summary_path": str(repo_root / P0_NOWCAST_VERIFICATION_CSV_PATH),
        "source_local_conflict_report_path": str(local_source_conflict_report_path),
        "source_local_conflict_summary_path": str(repo_root / LOCAL_SOURCE_CONFLICT_CSV_PATH),
        "peak_timing_verification_report_path": str(peak_timing_report_path),
        "peak_timing_verification_summary_path": str(repo_root / PEAK_TIMING_VERIFICATION_CSV_PATH),
        "source_health_table_md_path": str(repo_root / SOURCE_HEALTH_TABLE_MD_PATH),
        "source_health_table_csv_path": str(repo_root / SOURCE_HEALTH_TABLE_CSV_PATH),
        "source_freshness_matrix_path": str(repo_root / SOURCE_FRESHNESS_MATRIX_CSV_PATH),
        "source_health_policy_path": str(repo_root / SOURCE_HEALTH_POLICY_PATH),
        "freshness_sla_spec_path": str(repo_root / FRESHNESS_SLA_SPEC_PATH),
        "runtime_source_status_report_path": str(repo_root / RUNTIME_SOURCE_STATUS_REPORT_PATH),
        "market_repricing_timeline_path": str(repo_root / MARKET_REPRICING_TIMELINE_CSV_PATH),
        "market_reaction_analysis_path": str(repo_root / MARKET_REACTION_ANALYSIS_PATH),
        "signal_vs_market_leadlag_path": str(repo_root / SIGNAL_VS_MARKET_LEADLAG_PATH),
        "repricing_casebook_path": str(repo_root / REPRICING_CASEBOOK_PATH),
        "signal_quality_audit_path": str(repo_root / SIGNAL_QUALITY_AUDIT_PATH),
        "signal_quality_ranking_path": str(repo_root / SIGNAL_QUALITY_RANKING_CSV_PATH),
        "signal_quality_metrics_path": str(repo_root / SIGNAL_QUALITY_METRICS_CSV_PATH),
        "signal_quality_city_matrix_path": str(repo_root / SIGNAL_QUALITY_CITY_MATRIX_CSV_PATH),
        "market_edge_timeline_path": str(repo_root / MARKET_EDGE_TIMELINE_CSV_PATH),
        "market_edge_city_regime_matrix_path": str(repo_root / MARKET_EDGE_CITY_REGIME_MATRIX_CSV_PATH),
        "market_edge_five_minute_windows_path": str(repo_root / MARKET_EDGE_FIVE_MINUTE_WINDOWS_CSV_PATH),
        "lead_lag_market_edge_study_path": str(repo_root / LEAD_LAG_MARKET_EDGE_STUDY_PATH),
        "nightly_weather_edge_brief_path": str(repo_root / NIGHTLY_WEATHER_EDGE_BRIEF_PATH),
        "nightly_action_map_path": str(repo_root / NIGHTLY_ACTION_MAP_CSV_PATH),
        "city_status_matrix_path": str(repo_root / CITY_STATUS_MATRIX_CSV_PATH),
        "morning_exec_summary_path": str(repo_root / MORNING_EXEC_SUMMARY_PATH),
        "shadow_metrics_path": str(shadow_outputs.get("shadow_metrics_path", repo_root / SHADOW_METRICS_CSV_PATH)),
        "shadow_evaluation_report_path": str(shadow_outputs.get("shadow_evaluation_report_path", repo_root / SHADOW_EVALUATION_REPORT_PATH)),
        "temperature_truth_contract_path": str(repo_root / TEMPERATURE_TRUTH_CONTRACT_PATH),
        "temperature_truth_contract_matrix_path": str(repo_root / TEMPERATURE_TRUTH_CONTRACT_MATRIX_PATH),
        "hard_max_alert_alignment_path": str(repo_root / HARD_MAX_ALERT_ALIGNMENT_PATH),
        "hard_max_alert_cases_path": str(repo_root / HARD_MAX_ALERT_CASES_PATH),
        "settlement_alignment_report_path": str(repo_root / SETTLEMENT_ALIGNMENT_REPORT_PATH),
        "settlement_alignment_csv_path": str(repo_root / SETTLEMENT_ALIGNMENT_CSV_PATH),
        "temperature_decision_ladder_path": str(repo_root / TEMPERATURE_DECISION_LADDER_PATH),
        "temperature_decision_ladder_csv_path": str(repo_root / TEMPERATURE_DECISION_LADDER_CSV_PATH),
        "temperature_regression_audit_path": str(repo_root / TEMPERATURE_REGRESSION_AUDIT_PATH),
        "temperature_regression_audit_csv_path": str(repo_root / TEMPERATURE_REGRESSION_AUDIT_CSV_PATH),
        "nightly_temperature_quality_report_path": str(repo_root / NIGHTLY_TEMPERATURE_QUALITY_REPORT_PATH),
        "temperature_role_split_path": str(repo_root / TEMPERATURE_ROLE_SPLIT_PATH),
        "temperature_safety_dashboard_path": str(repo_root / TEMPERATURE_SAFETY_DASHBOARD_PATH),
        "temperature_safety_dashboard_csv_path": str(repo_root / TEMPERATURE_SAFETY_DASHBOARD_CSV_PATH),
        "model_signal_layer_path": str(repo_root / MODEL_SIGNAL_LAYER_PATH),
        "model_signal_layer_csv_path": str(repo_root / MODEL_SIGNAL_LAYER_CSV_PATH),
        "model_agreement_audit_path": str(repo_root / MODEL_AGREEMENT_AUDIT_PATH),
        "hot_market_alert_design_path": str(repo_root / HOT_MARKET_ALERT_DESIGN_PATH),
        "hot_market_city_map_csv_path": str(repo_root / HOT_MARKET_CITY_MAP_CSV_PATH),
        "preconfirmation_rules_path": str(repo_root / PRECONFIRMATION_RULES_PATH),
        "alert_latency_audit_path": str(repo_root / ALERT_LATENCY_AUDIT_PATH),
        "range_hint_layer_path": str(repo_root / RANGE_HINT_LAYER_PATH),
        "range_hint_layer_csv_path": str(repo_root / RANGE_HINT_LAYER_CSV_PATH),
        "laddering_cases_path": str(repo_root / LADDERING_CASES_PATH),
        "historical_hint_calibration_path": str(repo_root / HISTORICAL_HINT_CALIBRATION_PATH),
        "historical_hint_cases_csv_path": str(repo_root / HISTORICAL_HINT_CASES_CSV_PATH),
        "city_hist_pattern_map_path": str(repo_root / CITY_HIST_PATTERN_MAP_PATH),
        "backtest_support_audit_path": str(repo_root / BACKTEST_SUPPORT_AUDIT_PATH),
        "odds_reliability_audit_path": str(repo_root / ODDS_RELIABILITY_AUDIT_PATH),
        "settlement_verification_audit_path": str(repo_root / SETTLEMENT_VERIFICATION_AUDIT_PATH),
        "support_maturity_map_path": str(repo_root / SUPPORT_MATURITY_MAP_PATH),
        "source_health_upgrade_plan_path": str(repo_root / SOURCE_HEALTH_UPGRADE_PLAN_PATH),
        "nightly_latency_audit_path": str(repo_root / NIGHTLY_LATENCY_AUDIT_PATH),
        "nightly_truth_divergence_path": str(repo_root / NIGHTLY_TRUTH_DIVERGENCE_PATH),
        "nightly_support_noise_path": str(repo_root / NIGHTLY_SUPPORT_NOISE_PATH),
        "nightly_alert_timing_path": str(repo_root / NIGHTLY_ALERT_TIMING_PATH),
        "nightly_system_summary_path": str(repo_root / NIGHTLY_SYSTEM_SUMMARY_PATH),
        "nightly_cases_csv_path": str(repo_root / NIGHTLY_CASES_CSV_PATH),
        "fix_next_cities_evidence_path": str(repo_root / FIX_NEXT_CITIES_EVIDENCE_PATH),
        "fix_next_cities_latency_csv_path": str(repo_root / FIX_NEXT_CITIES_LATENCY_CSV_PATH),
        "fix_next_city_transitions_path": str(repo_root / FIX_NEXT_CITY_TRANSITIONS_PATH),
        "fix_next_city_actions_path": str(repo_root / FIX_NEXT_CITY_ACTIONS_PATH),
        "active_trading_watchlist_path": str(repo_root / ACTIVE_TRADING_WATCHLIST_PATH),
        "active_trading_truth_alignment_csv_path": str(repo_root / ACTIVE_TRADING_TRUTH_ALIGNMENT_CSV_PATH),
        "active_trading_alert_timing_path": str(repo_root / ACTIVE_TRADING_ALERT_TIMING_PATH),
        "active_trading_support_noise_path": str(repo_root / ACTIVE_TRADING_SUPPORT_NOISE_PATH),
        "active_trading_status_path": str(repo_root / ACTIVE_TRADING_STATUS_PATH),
        "active_trading_action_plan_path": str(repo_root / ACTIVE_TRADING_ACTION_PLAN_PATH),
        "active_trading_action_plan_csv_path": str(repo_root / ACTIVE_TRADING_ACTION_PLAN_CSV_PATH),
        "backtest_runtime_guard_path": str(backtest_guard_outputs.get("report_path", repo_root / BACKTEST_RUNTIME_GUARD_PATH)),
        "backtest_runtime_guard_csv_path": str(backtest_guard_outputs.get("csv_path", repo_root / BACKTEST_RUNTIME_GUARD_CSV_PATH)),
        "backtest_runtime_guard_json_path": str(backtest_guard_outputs.get("json_path", repo_root / BACKTEST_RUNTIME_GUARD_JSON_PATH)),
        "backtest_operations_plan_path": str(backtest_operations_outputs.get("report_path", repo_root / BACKTEST_OPERATIONS_REPORT_PATH)),
        "backtest_lineage_audit_csv_path": str(backtest_operations_outputs.get("lineage_csv_path", repo_root / BACKTEST_LINEAGE_CSV_PATH)),
        "backtest_closeout_accumulator_csv_path": str(backtest_operations_outputs.get("closeout_csv_path", repo_root / BACKTEST_CLOSEOUT_ACCUMULATOR_CSV_PATH)),
        "backtest_promotion_criteria_csv_path": str(backtest_operations_outputs.get("promotion_csv_path", repo_root / BACKTEST_PROMOTION_CRITERIA_CSV_PATH)),
        "backtest_city_dashboard_csv_path": str(backtest_operations_outputs.get("dashboard_csv_path", repo_root / BACKTEST_CITY_DASHBOARD_CSV_PATH)),
        "backtest_closeout_accumulator_json_path": str(backtest_operations_outputs.get("closeout_json_path", repo_root / BACKTEST_CLOSEOUT_ACCUMULATOR_JSON_PATH)),
        "promotion_engine_spec_path": str(city_promotion_outputs.get("spec_path", repo_root / PROMOTION_ENGINE_SPEC_PATH)),
        "city_promotion_matrix_path": str(city_promotion_outputs.get("matrix_path", repo_root / CITY_PROMOTION_MATRIX_PATH)),
        "promotion_thresholds_path": str(city_promotion_outputs.get("thresholds_path", repo_root / PROMOTION_THRESHOLDS_PATH)),
        "city_upgrade_blockers_path": str(city_promotion_outputs.get("blockers_path", repo_root / CITY_UPGRADE_BLOCKERS_PATH)),
        "operator_dashboard_spec_path": str(operator_dashboard_outputs.get("spec_path", repo_root / OPERATOR_DASHBOARD_SPEC_PATH)),
        "operator_city_panel_path": str(operator_dashboard_outputs.get("panel_path", repo_root / OPERATOR_CITY_PANEL_PATH)),
        "operator_priority_queue_path": str(operator_dashboard_outputs.get("queue_path", repo_root / OPERATOR_PRIORITY_QUEUE_PATH)),
        "system_health_surface_path": str(operator_dashboard_outputs.get("health_path", repo_root / SYSTEM_HEALTH_SURFACE_PATH)),
        "settlement_intelligence_map_path": str(settlement_intelligence_outputs.get("map_path", repo_root / SETTLEMENT_INTELLIGENCE_MAP_PATH)),
        "city_settlement_profile_path": str(settlement_intelligence_outputs.get("profile_csv_path", repo_root / CITY_SETTLEMENT_PROFILE_PATH)),
        "mismatch_registry_v2_path": str(settlement_intelligence_outputs.get("registry_path", repo_root / MISMATCH_REGISTRY_V2_PATH)),
        "settlement_risk_buckets_path": str(settlement_intelligence_outputs.get("risk_buckets_path", repo_root / SETTLEMENT_RISK_BUCKETS_PATH)),
        "trading_console_spec_path": str(trading_console_outputs.get("spec_path", repo_root / TRADING_CONSOLE_SPEC_PATH)),
        "trading_console_city_matrix_path": str(trading_console_outputs.get("matrix_path", repo_root / TRADING_CONSOLE_CITY_MATRIX_PATH)),
        "operator_recommendation_surface_path": str(trading_console_outputs.get("recommendation_path", repo_root / OPERATOR_RECOMMENDATION_SURFACE_PATH)),
        "trading_priority_board_path": str(trading_console_outputs.get("priority_path", repo_root / TRADING_PRIORITY_BOARD_PATH)),
        "operator_console_daily_summary_path": str(operator_console_product_outputs.get("summary_path", repo_root / OPERATOR_CONSOLE_DAILY_SUMMARY_PATH)),
        "city_edge_ranking_path": str(operator_console_product_outputs.get("edge_ranking_path", repo_root / CITY_EDGE_RANKING_PATH)),
        "trend_change_log_path": str(operator_console_product_outputs.get("trend_path", repo_root / TREND_CHANGE_LOG_PATH)),
        "repair_queue_path": str(operator_console_product_outputs.get("repair_queue_path", repo_root / REPAIR_QUEUE_PATH)),
        "why_not_trade_reasons_path": str(operator_console_product_outputs.get("why_not_trade_path", repo_root / WHY_NOT_TRADE_REASONS_PATH)),
        "operator_console_state_path": str(operator_console_product_outputs.get("state_path", repo_root / OPERATOR_CONSOLE_STATE_PATH)),
        "llbg_quality_pack_path": str(llbg_quality_pack_outputs.get("quality_pack_path", repo_root / LLBG_QUALITY_PACK_MD_PATH)),
        "llbg_quality_pack_csv_path": str(llbg_quality_pack_outputs.get("quality_pack_csv_path", repo_root / LLBG_QUALITY_PACK_CSV_PATH)),
        "llbg_quality_pack_delta_path": str(llbg_quality_pack_outputs.get("delta_path", repo_root / LLBG_QUALITY_PACK_DELTA_PATH)),
        "llbg_quality_status_json_path": str(llbg_quality_pack_outputs.get("status_json_path", repo_root / LLBG_QUALITY_STATUS_JSON_PATH)),
        "llbg_operator_card_path": str(llbg_quality_pack_outputs.get("operator_card_path", repo_root / LLBG_OPERATOR_CARD_PATH)),
        "llbg_autonomous_watch_path": str(llbg_autonomous_watch_outputs.get("watch_md_path", repo_root / LLBG_AUTONOMOUS_WATCH_MD_PATH)),
        "llbg_autonomous_watch_csv_path": str(llbg_autonomous_watch_outputs.get("watch_csv_path", repo_root / LLBG_AUTONOMOUS_WATCH_CSV_PATH)),
        "llbg_bucket_policy_rank_path": str(llbg_autonomous_watch_outputs.get("bucket_rank_path", repo_root / LLBG_BUCKET_POLICY_RANK_PATH)),
        "llbg_source_trust_refresh_path": str(llbg_autonomous_watch_outputs.get("source_trust_refresh_path", repo_root / LLBG_SOURCE_TRUST_REFRESH_PATH)),
        "llbg_timing_lag_audit_path": str(llbg_autonomous_watch_outputs.get("timing_lag_audit_path", repo_root / LLBG_TIMING_LAG_AUDIT_PATH)),
        "llbg_consensus_refresh_path": str(llbg_autonomous_watch_outputs.get("consensus_refresh_path", repo_root / LLBG_CONSENSUS_REFRESH_PATH)),
        "green_cities_status_path": str(green_cities_outputs.get("status_md_path", repo_root / GREEN_CITIES_STATUS_MD_PATH)),
        "green_cities_status_csv_path": str(green_cities_outputs.get("status_csv_path", repo_root / GREEN_CITIES_STATUS_CSV_PATH)),
        "green_cities_drift_path": str(green_cities_outputs.get("drift_csv_path", repo_root / GREEN_CITIES_DRIFT_CSV_PATH)),
        "green_cities_support_readiness_path": str(green_cities_outputs.get("support_readiness_path", repo_root / GREEN_CITIES_SUPPORT_READINESS_PATH)),
        "green_cities_exceptions_path": str(green_cities_outputs.get("exceptions_path", repo_root / GREEN_CITIES_EXCEPTIONS_PATH)),
        "night_paris_quality_pack_path": str(night_paris_outputs.get("quality_pack_path", repo_root / NIGHT_PARIS_QUALITY_PACK_MD_PATH)),
        "night_paris_quality_pack_csv_path": str(night_paris_outputs.get("quality_pack_csv_path", repo_root / NIGHT_PARIS_QUALITY_PACK_CSV_PATH)),
        "night_paris_quality_delta_path": str(night_paris_outputs.get("delta_path", repo_root / NIGHT_PARIS_QUALITY_DELTA_PATH)),
        "night_paris_quality_status_json_path": str(night_paris_outputs.get("status_json_path", repo_root / NIGHT_PARIS_QUALITY_STATUS_JSON_PATH)),
        "night_paris_operator_card_path": str(night_paris_outputs.get("operator_card_path", repo_root / NIGHT_PARIS_OPERATOR_CARD_PATH)),
        "paris_tmin_archive_path": str(paris_tmin_outputs.get("archive_path", repo_root / PARIS_TMIN_ARCHIVE_PATH)),
        "paris_tmin_archive_quality_path": str(paris_tmin_outputs.get("archive_quality_path", repo_root / PARIS_TMIN_ARCHIVE_QUALITY_PATH)),
        "paris_tmin_settlement_contract_path": str(paris_tmin_outputs.get("settlement_contract_path", repo_root / PARIS_TMIN_SETTLEMENT_CONTRACT_PATH)),
        "paris_tmin_current_market_edge_path": str(paris_tmin_outputs.get("current_market_edge_path", repo_root / PARIS_TMIN_CURRENT_MARKET_EDGE_PATH)),
        "paris_tmin_trading_rules_path": str(paris_tmin_outputs.get("trading_rules_path", repo_root / PARIS_TMIN_TRADING_RULES_PATH)),
        "paris_tmin_monitoring_loop_path": str(paris_tmin_outputs.get("monitoring_loop_path", repo_root / PARIS_TMIN_MONITORING_LOOP_PATH)),
        "paris_tmin_nightly_log_path": str(paris_tmin_outputs.get("nightly_log_path", repo_root / PARIS_TMIN_NIGHTLY_LOG_PATH)),
        "paris_tmin_closeout_log_path": str(paris_tmin_outputs.get("closeout_log_path", repo_root / PARIS_TMIN_CLOSEOUT_LOG_PATH)),
        "paris_tmin_operational_verdict_path": str(paris_tmin_outputs.get("operational_verdict_path", repo_root / PARIS_TMIN_OPERATIONAL_VERDICT_PATH)),
        "paris_tmin_settlement_verification_path": str(paris_tmin_settlement_outputs.get("settlement_verification_path", repo_root / PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH)),
        "paris_tmin_settlement_verdict_path": str(paris_tmin_settlement_outputs.get("settlement_verdict_path", repo_root / PARIS_TMIN_SETTLEMENT_VERDICT_PATH)),
        "paris_tmin_model_calibration_matrix_path": str(paris_tmin_forecast_outputs.get("matrix_path", repo_root / PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH)),
        "paris_tmin_gfs_calibration_path": str(paris_tmin_forecast_outputs.get("gfs_calibration_path", repo_root / PARIS_TMIN_GFS_CALIBRATION_PATH)),
        "paris_tmin_ecmwf_calibration_path": str(paris_tmin_forecast_outputs.get("ecmwf_calibration_path", repo_root / PARIS_TMIN_ECMWF_CALIBRATION_PATH)),
        "paris_tmin_model_calibration_summary_path": str(paris_tmin_forecast_outputs.get("summary_path", repo_root / PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH)),
        "paris_tmin_model_corrections_path": str(paris_tmin_forecast_outputs.get("corrections_path", repo_root / PARIS_TMIN_MODEL_CORRECTIONS_PATH)),
        "paris_tmin_model_decision_path": str(paris_tmin_forecast_outputs.get("decision_path", repo_root / PARIS_TMIN_MODEL_DECISION_PATH)),
        "paris_tmin_market_odds_history_path": str(paris_tmin_market_intelligence_outputs.get("market_odds_history_path", repo_root / PARIS_TMIN_MARKET_ODDS_HISTORY_PATH)),
        "paris_tmin_market_bias_profile_path": str(paris_tmin_market_intelligence_outputs.get("market_bias_profile_path", repo_root / PARIS_TMIN_MARKET_BIAS_PROFILE_PATH)),
        "paris_tmin_market_bias_summary_path": str(paris_tmin_market_intelligence_outputs.get("market_bias_summary_path", repo_root / PARIS_TMIN_MARKET_BIAS_SUMMARY_PATH)),
        "paris_tmin_edge_patterns_path": str(paris_tmin_market_intelligence_outputs.get("edge_patterns_path", repo_root / PARIS_TMIN_EDGE_PATTERNS_PATH)),
        "paris_tmin_trading_rules_v2_path": str(paris_tmin_market_intelligence_outputs.get("trading_rules_v2_path", repo_root / PARIS_TMIN_TRADING_RULES_V2_PATH)),
        "final_card_flow_path": str(final_card_flow_outputs.get("final_card_flow_path", repo_root / FINAL_CARD_FLOW_PATH)),
        "final_card_flow_matrix_path": str(final_card_flow_outputs.get("final_card_flow_matrix_path", repo_root / FINAL_CARD_FLOW_MATRIX_CSV_PATH)),
        "rollout_checklist_path": str(final_card_flow_outputs.get("rollout_checklist_path", repo_root / ROLLOUT_CHECKLIST_PATH)),
        "rollout_gate_decisions_path": str(final_card_flow_outputs.get("rollout_gate_decisions_path", repo_root / ROLLOUT_GATE_DECISIONS_PATH)),
        "decision_lab_output_path": str(decision_lab_outputs.get("decision_lab_output_path", repo_root / DECISION_LAB_OUTPUT_CSV_PATH)),
        "decision_lab_report_path": str(decision_lab_outputs.get("decision_lab_report_path", repo_root / DECISION_LAB_REPORT_PATH)),
        "threshold_positioning_policy_path": str(threshold_policy_outputs.get("policy_path", repo_root / THRESHOLD_POSITIONING_POLICY_PATH)),
        "threshold_positioning_matrix_path": str(threshold_policy_outputs.get("threshold_matrix_path", repo_root / THRESHOLD_POSITIONING_MATRIX_CSV_PATH)),
        "current_positioning_matrix_path": str(threshold_policy_outputs.get("current_positioning_path", repo_root / CURRENT_POSITIONING_MATRIX_CSV_PATH)),
        "conservative_mode_policy_path": str(threshold_policy_outputs.get("conservative_mode_path", repo_root / CONSERVATIVE_MODE_POLICY_PATH)),
        "shadow_action_guardrails_path": str(guardrail_outputs.get("guardrails_path", repo_root / SHADOW_ACTION_GUARDRAILS_PATH)),
        "decision_gate_spec_path": str(guardrail_outputs.get("decision_gate_path", repo_root / DECISION_GATE_SPEC_PATH)),
        "promotion_criteria_matrix_path": str(guardrail_outputs.get("promotion_criteria_path", repo_root / PROMOTION_CRITERIA_MATRIX_CSV_PATH)),
        "shadow_mode_policy_path": str(guardrail_outputs.get("shadow_mode_policy_path", repo_root / SHADOW_MODE_POLICY_PATH)),
        "canary_entry_conditions_path": str(guardrail_outputs.get("canary_entry_conditions_path", repo_root / CANARY_ENTRY_CONDITIONS_PATH)),
        "blocked_action_log_path": str(guardrail_outputs.get("blocked_action_log_path", repo_root / BLOCKED_ACTION_LOG_CSV_PATH)),
        "ecmwf_ai_benchmark_spec_path": str(ecmwf_ai_outputs["spec_path"]),
        "ecmwf_aifs_single_comparison_path": str(ecmwf_ai_outputs["single_csv_path"]),
        "ecmwf_aifs_ens_comparison_path": str(ecmwf_ai_outputs["ens_csv_path"]),
        "ecmwf_ai_vs_internal_leadlag_path": str(ecmwf_ai_outputs["leadlag_report_path"]),
        "ecmwf_ai_station_matrix_path": str(ecmwf_ai_outputs["station_matrix_path"]),
        "ecmwf_ai_shadow_report_path": str(ecmwf_ai_outputs["shadow_report_path"]),
        "ecmwf_ai_integration_notes_path": str(ecmwf_ai_outputs["integration_notes_path"]),
        "ecmwf_benchmark_deepening_spec_path": str(ecmwf_ai_deepening_outputs["spec_path"]),
        "ecmwf_ens_coverage_report_path": str(ecmwf_ai_deepening_outputs["coverage_path"]),
        "ecmwf_regime_scorecards_path": str(ecmwf_ai_deepening_outputs["scorecards_path"]),
        "ecmwf_calibration_report_path": str(ecmwf_ai_deepening_outputs["calibration_path"]),
        "ecmwf_leadlag_deep_dive_path": str(ecmwf_ai_deepening_outputs["leadlag_path"]),
        "ecmwf_decision_usefulness_matrix_path": str(ecmwf_ai_deepening_outputs["usefulness_path"]),
        "ecmwf_deepening_shadow_report_path": str(ecmwf_ai_deepening_outputs["shadow_report_path"]),
        "nightly_integration_changelog_path": str(nightly_integration_changelog_path),
        "nightly_package_run_report_path": str(nightly_report_path),
        "nightly_artifact_integrity_check_path": str(repo_root / NIGHTLY_ARTIFACT_INTEGRITY_CSV_PATH),
        "monitoring_nightly_status_json_path": str(nightly_monitoring_outputs["json_path"]),
        "monitoring_nightly_status_csv_path": str(nightly_monitoring_outputs["csv_path"]),
        "monitoring_summary_path": str(nightly_monitoring_outputs["summary_path"]),
        "module_status_rows": module_status_rows,
    }


def main() -> None:
    result = run_upgrade_package(REPO_ROOT)
    print(result["debug_report_path"])
    print(result["debug_diagnostics_path"])
    print(result["debug_path_matrix_path"])
    print(result["report_path"])
    print(result["verification_completeness_path"])
    print(result["confidence_calibration_path"])
    print(result["confidence_activation_criteria_path"])
    print(result["confidence_rollout_plan_path"])
    print(result["confidence_activation_readiness_csv_path"])
    print(result["backtest_summary_path"])
    print(result["city_reliability_path"])
    print(result["source_regime_reliability_path"])
    print(result["city_regime_reliability_path"])
    print(result["candidate_matrix_path"])
    print(result["upgrade_matrix_path"])
    print(result["verification_scenario_library_path"])
    print(result["verification_scenario_matrix_path"])
    print(result["source_stress_test_report_path"])
    print(result["source_stress_test_matrix_path"])
    print(result["source_alerts_daily_path"])
    print(result["city_watchlist_path"])
    print(result["operator_brief_style_guide_path"])
    print(result["p0_city_dossiers_path"])
    print(result["p0_city_priority_table_path"])
    print(result["source_pilot_evaluation_path"])
    print(result["live_verification_monitor_path"])
    print(result["verification_daily_trend_path"])
    print(result["verification_grade_daily_path"])
    print(result["sparse_field_monitor_path"])
    print(result["city_support_trend_path"])
    print(result["calibration_movement_path"])
    print(result["speci_auto_pilot_path"])
    print(result["speci_auto_pilot_csv_path"])
    print(result["source_speci_auto_success_metrics_path"])
    print(result["source_speci_auto_reeval_plan_path"])
    print(result["source_closeout_audit_report_path"])
    print(result["source_closeout_audit_summary_path"])
    print(result["p0_nowcast_verification_report_path"])
    print(result["p0_nowcast_verification_summary_path"])
    print(result["source_local_conflict_report_path"])
    print(result["source_local_conflict_summary_path"])
    print(result["peak_timing_verification_report_path"])
    print(result["peak_timing_verification_summary_path"])
    print(result["source_health_table_md_path"])
    print(result["source_health_table_csv_path"])
    print(result["source_freshness_matrix_path"])
    print(result["source_health_policy_path"])
    print(result["freshness_sla_spec_path"])
    print(result["runtime_source_status_report_path"])
    print(result["market_repricing_timeline_path"])
    print(result["market_reaction_analysis_path"])
    print(result["signal_vs_market_leadlag_path"])
    print(result["repricing_casebook_path"])
    print(result["signal_quality_audit_path"])
    print(result["signal_quality_ranking_path"])
    print(result["signal_quality_metrics_path"])
    print(result["signal_quality_city_matrix_path"])
    print(result["market_edge_timeline_path"])
    print(result["market_edge_city_regime_matrix_path"])
    print(result["market_edge_five_minute_windows_path"])
    print(result["lead_lag_market_edge_study_path"])
    print(result["nightly_weather_edge_brief_path"])
    print(result["nightly_action_map_path"])
    print(result["city_status_matrix_path"])
    print(result["morning_exec_summary_path"])
    print(result["shadow_metrics_path"])
    print(result["shadow_evaluation_report_path"])
    print(result["decision_lab_output_path"])
    print(result["decision_lab_report_path"])
    print(result["threshold_positioning_policy_path"])
    print(result["threshold_positioning_matrix_path"])
    print(result["current_positioning_matrix_path"])
    print(result["conservative_mode_policy_path"])
    print(result["shadow_action_guardrails_path"])
    print(result["decision_gate_spec_path"])
    print(result["promotion_criteria_matrix_path"])
    print(result["shadow_mode_policy_path"])
    print(result["canary_entry_conditions_path"])
    print(result["blocked_action_log_path"])
    print(result["ecmwf_ai_benchmark_spec_path"])
    print(result["ecmwf_aifs_single_comparison_path"])
    print(result["ecmwf_aifs_ens_comparison_path"])
    print(result["ecmwf_ai_vs_internal_leadlag_path"])
    print(result["ecmwf_ai_station_matrix_path"])
    print(result["ecmwf_ai_shadow_report_path"])
    print(result["ecmwf_ai_integration_notes_path"])
    print(result["ecmwf_benchmark_deepening_spec_path"])
    print(result["ecmwf_ens_coverage_report_path"])
    print(result["ecmwf_regime_scorecards_path"])
    print(result["ecmwf_calibration_report_path"])
    print(result["ecmwf_leadlag_deep_dive_path"])
    print(result["ecmwf_decision_usefulness_matrix_path"])
    print(result["ecmwf_deepening_shadow_report_path"])
    print(result["confidence_calibration_v3_preview_path"])
    print(result["confidence_calibration_v3_preview_csv_path"])
    print(result["polymarket_readiness_framework_path"])
    print(result["trade_eligibility_rules_path"])
    print(result["trade_no_go_conditions_path"])
    print(result["evidence_maturity_roadmap_path"])
    print(result["stage_progress_matrix_path"])
    print(result["backtest_operations_plan_path"])
    print(result["backtest_lineage_audit_csv_path"])
    print(result["backtest_closeout_accumulator_csv_path"])
    print(result["backtest_promotion_criteria_csv_path"])
    print(result["backtest_city_dashboard_csv_path"])
    print(result["backtest_closeout_accumulator_json_path"])
    print(result["promotion_engine_spec_path"])
    print(result["city_promotion_matrix_path"])
    print(result["promotion_thresholds_path"])
    print(result["city_upgrade_blockers_path"])
    print(result["operator_dashboard_spec_path"])
    print(result["operator_city_panel_path"])
    print(result["operator_priority_queue_path"])
    print(result["system_health_surface_path"])
    print(result["settlement_intelligence_map_path"])
    print(result["city_settlement_profile_path"])
    print(result["mismatch_registry_v2_path"])
    print(result["settlement_risk_buckets_path"])
    print(result["trading_console_spec_path"])
    print(result["trading_console_city_matrix_path"])
    print(result["operator_recommendation_surface_path"])
    print(result["trading_priority_board_path"])
    print(result["operator_console_daily_summary_path"])
    print(result["city_edge_ranking_path"])
    print(result["trend_change_log_path"])
    print(result["repair_queue_path"])
    print(result["why_not_trade_reasons_path"])
    print(result["operator_console_state_path"])
    print(result["llbg_quality_pack_path"])
    print(result["llbg_quality_pack_csv_path"])
    print(result["llbg_quality_pack_delta_path"])
    print(result["llbg_quality_status_json_path"])
    print(result["llbg_operator_card_path"])
    print(result["llbg_autonomous_watch_path"])
    print(result["llbg_autonomous_watch_csv_path"])
    print(result["llbg_bucket_policy_rank_path"])
    print(result["llbg_source_trust_refresh_path"])
    print(result["llbg_timing_lag_audit_path"])
    print(result["llbg_consensus_refresh_path"])
    print(result["green_cities_status_path"])
    print(result["green_cities_status_csv_path"])
    print(result["green_cities_drift_path"])
    print(result["green_cities_support_readiness_path"])
    print(result["green_cities_exceptions_path"])
    print(result["nightly_integration_changelog_path"])
    print(result["nightly_package_run_report_path"])
    print(result["nightly_artifact_integrity_check_path"])
    print(result["monitoring_nightly_status_json_path"])
    print(result["monitoring_nightly_status_csv_path"])
    print(result["monitoring_summary_path"])


if __name__ == "__main__":
    main()

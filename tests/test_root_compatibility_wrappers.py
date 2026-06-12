from __future__ import annotations

import importlib
from pathlib import Path

from project_paths import BASE_DIR


WRAPPER_TARGETS = {
    "project_ankara_manual_pilot_policy": "experiments.project_ankara_manual_pilot_policy",
    "project_ankara_pilot_log": "experiments.project_ankara_pilot_log",
    "project_ankara_recent_archive_repair": "legacy.project_ankara_recent_archive_repair",
    "project_ankara_settlement_refresh": "legacy.project_ankara_settlement_refresh",
    "project_auto_paper_executor": "trading.project_auto_paper_executor",
    "project_auto_trading_bot": "trading.project_auto_trading_bot",
    "project_backtest_verification": "evidence.project_backtest_verification",
    "project_backtest_operations": "analysis.project_backtest_operations",
    "project_cloud_timing": "analysis.project_cloud_timing",
    "project_active_trading_watchlist": "analysis.project_active_trading_watchlist",
    "project_dry_run_recorder": "monitoring.project_dry_run_recorder",
    "project_evidence_reports": "evidence.project_evidence_reports",
    "project_explanations": "core.project_explanations",
    "project_fix_next_cities": "legacy.project_fix_next_cities",
    "project_hot_market_alerts": "trading.project_hot_market_alerts",
    "project_moscow_live_archive": "legacy.project_moscow_live_archive",
    "project_micro_live_entries": "trading.project_micro_live_entries",
    "project_manual_trading_operator_console": "monitoring.project_manual_trading_operator_console",
    "project_night_evidence_autopilot": "experiments.project_night_evidence_autopilot",
    "project_nightly_decision": "analysis.project_nightly_decision",
    "project_nightly_system_audit": "analysis.project_nightly_system_audit",
    "project_monitoring": "monitoring.project_monitoring",
    "project_operator_console_product": "analysis.project_operator_console_product",
    "project_operator_dashboard": "analysis.project_operator_dashboard",
    "project_operator_report": "analysis.project_operator_report",
    "project_parallel_consensus": "evidence.project_parallel_consensus",
    "project_polymarket_live_executor": "trading.project_polymarket_live_executor",
    "project_product_control_layer": "analysis.project_product_control_layer",
    "project_post_analysis": "analysis.project_post_analysis",
    "project_performance": "analysis.project_performance",
    "project_resolution_guard": "gates.project_resolution_guard",
    "project_runtime": "core.project_runtime",
    "project_settlement_intelligence": "analysis.project_settlement_intelligence",
    "project_shadow_challenger": "analysis.project_shadow_challenger",
    "project_shadow_watch_scoreboard": "monitoring.project_shadow_watch_scoreboard",
    "project_signal_quality": "analysis.project_signal_quality",
    "project_source_reliability": "evidence.project_source_reliability",
    "project_source_verification": "evidence.project_source_verification",
    "project_system_source_reliability_hardening": "analysis.project_system_source_reliability_hardening",
    "project_station_consensus": "evidence.project_station_consensus",
    "project_support_layer_rollout": "gates.project_support_layer_rollout",
    "project_temperature_truth": "evidence.project_temperature_truth",
    "project_thermal_core": "core.project_thermal_core",
    "project_trade_tickets": "trading.project_trade_tickets",
    "project_paris_dual_readiness": "legacy.project_paris_dual_readiness",
    "project_paris_tmin_evidence_refresh": "legacy.project_paris_tmin_evidence_refresh",
    "project_paris_tmin_forecast_calibration": "legacy.project_paris_tmin_forecast_calibration",
    "project_paris_tmin_market": "legacy.project_paris_tmin_market",
    "project_paris_tmin_market_intelligence": "legacy.project_paris_tmin_market_intelligence",
    "project_paris_tmin_settlement_verification": "legacy.project_paris_tmin_settlement_verification",
    "project_paris_tmin_telegram": "legacy.project_paris_tmin_telegram",
    "project_trade_feed": "trading.project_trade_feed",
    "project_trading_console": "analysis.project_trading_console",
    "project_trading": "trading.project_trading",
    "project_wu_history_confirm": "sources.project_wu_history_confirm",
}


ROOT_WRAPPER_MANIFEST = BASE_DIR / "config" / "root_python_compatibility_wrappers.txt"


def public_exports(module) -> set[str]:
    return {name for name in dir(module) if not name.startswith("_")}


def test_project_wrapper_manifest_matches_project_wrapper_targets() -> None:
    manifest_rows = {
        line.strip().removesuffix(".py")
        for line in ROOT_WRAPPER_MANIFEST.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("project_")
    }
    assert manifest_rows == set(WRAPPER_TARGETS)


def test_root_compatibility_wrappers_reexport_canonical_modules() -> None:
    for wrapper_name, target_name in WRAPPER_TARGETS.items():
        wrapper = importlib.import_module(wrapper_name)
        target = importlib.import_module(target_name)
        wrapper_exports = set(getattr(wrapper, "__all__", public_exports(wrapper)))

        assert wrapper_exports, wrapper_name
        for name in sorted(wrapper_exports):
            assert hasattr(target, name), f"{target_name}.{name}"
            assert getattr(wrapper, name) is getattr(target, name), f"{wrapper_name}.{name}"

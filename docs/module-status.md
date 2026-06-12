# Root Module Status

Phase-1 inventory for root `project_*.py` modules. Do not relocate a module from
the root until its imports, runner usage, and tests are checked. Status values:
`active_entrypoint`, `active_helper`, `legacy_referenced`, `legacy_unused`,
`experiment`.

| Module | Status | Notes |
| --- | --- | --- |
| `project_active_trading_watchlist.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_active_trading_watchlist.py`, root path retained for tests and stable imports. |
| `project_ankara_manual_pilot_policy.py` | experiment | Compatibility wrapper; implementation moved to `experiments/project_ankara_manual_pilot_policy.py`. |
| `project_ankara_pilot_log.py` | experiment | Compatibility wrapper; implementation moved to `experiments/project_ankara_pilot_log.py`. |
| `project_ankara_recent_archive_repair.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_ankara_recent_archive_repair.py`. |
| `project_ankara_settlement_refresh.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_ankara_settlement_refresh.py`. |
| `project_auto_paper_executor.py` | active_entrypoint | Compatibility wrapper; implementation moved to `trading/project_auto_paper_executor.py`, root path retained for scripts/tests and bot imports. |
| `project_auto_trading_bot.py` | active_entrypoint | Compatibility wrapper; implementation moved to `trading/project_auto_trading_bot.py`, root path retained for scripts/tests and stable bot imports. |
| `project_backtest_operations.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_backtest_operations.py`, root path retained for scripts/tests. |
| `project_backtest_verification.py` | active_helper | Compatibility wrapper; implementation moved to `evidence/project_backtest_verification.py`, root path retained for scripts/tests and stable imports. |
| `project_cloud_timing.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_cloud_timing.py`, root path retained for tests. |
| `project_config.py` | active_helper | Shared config. |
| `project_dry_run_recorder.py` | active_helper | Compatibility wrapper; implementation moved to `monitoring/project_dry_run_recorder.py`, root path retained for tests and stable imports. |
| `project_evidence_reports.py` | active_helper | Compatibility wrapper; implementation moved to `evidence/project_evidence_reports.py`, root path retained for tests and stable imports. |
| `project_explanations.py` | active_helper | Compatibility wrapper; implementation moved to `core/project_explanations.py`, root path retained for tests and stable imports. |
| `project_fix_next_cities.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_fix_next_cities.py`. |
| `project_hot_market_alerts.py` | active_helper | Compatibility wrapper; implementation moved to `trading/project_hot_market_alerts.py`, root path retained for Telegram/watch tests and stable imports. |
| `project_manual_trading_operator_console.py` | active_entrypoint | Compatibility wrapper; implementation moved to `monitoring/project_manual_trading_operator_console.py`, root path retained for unified/operator imports and tests. |
| `project_micro_live_entries.py` | active_helper | Compatibility wrapper; implementation moved to `trading/project_micro_live_entries.py`, root path retained for paper/live callers and tests. |
| `project_monitoring.py` | active_helper | Compatibility wrapper; implementation moved to `monitoring/project_monitoring.py`, root path retained for scripts/tests. |
| `project_moscow_live_archive.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_moscow_live_archive.py`. |
| `project_night_evidence_autopilot.py` | experiment | Compatibility wrapper; implementation moved to `experiments/project_night_evidence_autopilot.py`. |
| `project_nightly_decision.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_nightly_decision.py`, root path retained for scripts/tests. |
| `project_nightly_system_audit.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_nightly_system_audit.py`, root path retained for scripts/tests. |
| `project_operator_console_product.py` | active_entrypoint | Compatibility wrapper; implementation moved to `analysis/project_operator_console_product.py`, root path retained for scripts/tests. |
| `project_operator_dashboard.py` | active_entrypoint | Compatibility wrapper; implementation moved to `analysis/project_operator_dashboard.py`, root path retained for scripts/tests. |
| `project_operator_report.py` | active_entrypoint | Compatibility wrapper; implementation moved to `analysis/project_operator_report.py`, root path retained for stable imports. |
| `project_parallel_consensus.py` | active_helper | Compatibility wrapper; implementation moved to `evidence/project_parallel_consensus.py`, root path retained for tests and stable imports. |
| `project_paris_dual_readiness.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_dual_readiness.py`. |
| `project_paris_tmin_evidence_refresh.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_evidence_refresh.py`. |
| `project_paris_tmin_forecast_calibration.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_forecast_calibration.py`. |
| `project_paris_tmin_market.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_market.py`. |
| `project_paris_tmin_market_intelligence.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_market_intelligence.py`. |
| `project_paris_tmin_settlement_verification.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_settlement_verification.py`. |
| `project_paris_tmin_telegram.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_telegram.py`. |
| `project_paths.py` | active_helper | Core path contract; do not move without repo-wide migration. |
| `project_performance.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_performance.py`, root path retained for tests and stable imports. |
| `project_polymarket_live_executor.py` | active_entrypoint | Compatibility wrapper; implementation moved to `trading/project_polymarket_live_executor.py`, root path retained for scripts/tests and auto-bot imports. |
| `project_post_analysis.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_post_analysis.py`, root path retained for tests and stable imports. |
| `project_product_control_layer.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_product_control_layer.py`, root path retained for tests and stable references. |
| `project_resolution_guard.py` | active_helper | Compatibility wrapper; implementation moved to `gates/project_resolution_guard.py`, root path retained for scripts/tests and stable imports. |
| `project_runtime.py` | active_helper | Compatibility wrapper; implementation moved to `core/project_runtime.py`, root path retained for scripts/tests and stable runtime imports. |
| `project_settlement_intelligence.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_settlement_intelligence.py`, root path retained for tests and stable references. |
| `project_shadow_challenger.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_shadow_challenger.py`, root path retained for scripts/tests. |
| `project_shadow_watch_scoreboard.py` | active_helper | Compatibility wrapper; implementation moved to `monitoring/project_shadow_watch_scoreboard.py`, root path retained for tests. |
| `project_signal_quality.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_signal_quality.py`, root path retained for scripts/tests. |
| `project_source_reliability.py` | active_helper | Compatibility wrapper; implementation moved to `evidence/project_source_reliability.py`, root path retained for scripts/tests and stable imports. |
| `project_source_verification.py` | active_helper | Compatibility wrapper; implementation moved to `evidence/project_source_verification.py`, root path retained for scripts/tests and stable imports. |
| `project_station_consensus.py` | active_helper | Compatibility wrapper; implementation moved to `evidence/project_station_consensus.py`, root path retained for tests and stable imports. |
| `project_support_layer_rollout.py` | active_helper | Compatibility wrapper; implementation moved to `gates/project_support_layer_rollout.py`, root path retained for tests and stable imports. |
| `project_system_source_reliability_hardening.py` | active_helper | Compatibility wrapper; implementation moved to `analysis/project_system_source_reliability_hardening.py`, root path retained for tests and direct script execution. |
| `project_temperature_truth.py` | active_helper | Compatibility wrapper; implementation moved to `evidence/project_temperature_truth.py`, root path retained for scripts/tests and stable truth/alignment imports. |
| `project_thermal_core.py` | active_helper | Compatibility wrapper; implementation moved to `core/project_thermal_core.py`, root path retained for scripts/tests and stable thermal-gate imports. |
| `project_trade_feed.py` | active_helper | Compatibility wrapper; implementation moved to `trading/project_trade_feed.py`, root path retained for scripts/tests and stable runtime imports. |
| `project_trade_tickets.py` | active_helper | Compatibility wrapper; implementation moved to `trading/project_trade_tickets.py`, root path retained for tests and stable imports. |
| `project_trading.py` | active_helper | Compatibility wrapper; implementation moved to `trading/project_trading.py`, root path retained for tests and stable imports. |
| `project_trading_console.py` | active_entrypoint | Compatibility wrapper; implementation moved to `analysis/project_trading_console.py`, root path retained for scripts/tests. |
| `project_wu_history_confirm.py` | active_helper | Compatibility wrapper; implementation moved to `sources/project_wu_history_confirm.py`, root path retained for scripts/tests and stable truth-source imports. |

## Cleanup Defaults

- `active_entrypoint`: keep old path; wrapper required before any migration.
- `active_helper`: keep old path until imports are mapped and tests cover migration.
- `legacy_referenced`: eligible for relocation only after `rg` confirms old path references and a wrapper is added.
- `legacy_unused`: eligible for archive after a second audit pass.
- `experiment`: move to `experiments/` or `scripts/research/` only after confirming no runner/systemd dependency.

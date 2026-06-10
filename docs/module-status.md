# Root Module Status

Phase-1 inventory for root `project_*.py` modules. Do not relocate a module from
the root until its imports, runner usage, and tests are checked. Status values:
`active_entrypoint`, `active_helper`, `legacy_referenced`, `legacy_unused`,
`experiment`.

| Module | Status | Notes |
| --- | --- | --- |
| `project_active_trading_watchlist.py` | active_helper | Operator/watchlist support; keep root path until callers are mapped. |
| `project_ankara_manual_pilot_policy.py` | experiment | Compatibility wrapper; implementation moved to `experiments/project_ankara_manual_pilot_policy.py`. |
| `project_ankara_pilot_log.py` | experiment | Compatibility wrapper; implementation moved to `experiments/project_ankara_pilot_log.py`. |
| `project_ankara_recent_archive_repair.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_ankara_recent_archive_repair.py`. |
| `project_ankara_settlement_refresh.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_ankara_settlement_refresh.py`. |
| `project_auto_paper_executor.py` | active_entrypoint | Paper executor entrypoint; do not move in Phase 1. |
| `project_auto_trading_bot.py` | active_entrypoint | Bot entrypoint; do not move in Phase 1. |
| `project_backtest_operations.py` | active_helper | Backtest/operator support. |
| `project_backtest_verification.py` | active_helper | Backtest verification support. |
| `project_cloud_timing.py` | active_helper | Timing helper; verify before package migration. |
| `project_config.py` | active_helper | Shared config. |
| `project_dry_run_recorder.py` | active_helper | Dry-run and audit state helper. |
| `project_evidence_reports.py` | active_helper | Evidence report helper. |
| `project_explanations.py` | active_helper | User/operator explanation helper. |
| `project_fix_next_cities.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_fix_next_cities.py`. |
| `project_hot_market_alerts.py` | active_helper | Alert helper; do not move without Telegram/watch tests. |
| `project_manual_trading_operator_console.py` | active_entrypoint | Manual operator console. |
| `project_micro_live_entries.py` | active_helper | Micro-live/paper-adjacent entry logic. |
| `project_monitoring.py` | active_helper | Monitoring helper. |
| `project_moscow_live_archive.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_moscow_live_archive.py`. |
| `project_night_evidence_autopilot.py` | experiment | Compatibility wrapper; implementation moved to `experiments/project_night_evidence_autopilot.py`. |
| `project_nightly_decision.py` | active_helper | Nightly decision support. |
| `project_nightly_system_audit.py` | active_helper | Nightly audit support. |
| `project_operator_console_product.py` | active_entrypoint | Operator console product surface. |
| `project_operator_dashboard.py` | active_entrypoint | Dashboard surface. |
| `project_operator_report.py` | active_entrypoint | Operator report surface. |
| `project_parallel_consensus.py` | active_helper | Consensus helper. |
| `project_paris_dual_readiness.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_dual_readiness.py`. |
| `project_paris_tmin_evidence_refresh.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_evidence_refresh.py`. |
| `project_paris_tmin_forecast_calibration.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_forecast_calibration.py`. |
| `project_paris_tmin_market.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_market.py`. |
| `project_paris_tmin_market_intelligence.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_market_intelligence.py`. |
| `project_paris_tmin_settlement_verification.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_settlement_verification.py`. |
| `project_paris_tmin_telegram.py` | legacy_referenced | Compatibility wrapper; implementation moved to `legacy/project_paris_tmin_telegram.py`. |
| `project_paths.py` | active_helper | Core path contract; do not move without repo-wide migration. |
| `project_performance.py` | active_helper | Performance and reporting helper. |
| `project_polymarket_live_executor.py` | active_entrypoint | Live-adjacent executor; do not move in cleanup phases. |
| `project_post_analysis.py` | active_helper | Post-analysis helper. |
| `project_product_control_layer.py` | active_helper | Product/control layer helper. |
| `project_resolution_guard.py` | active_helper | Settlement/resolution guard. |
| `project_runtime.py` | active_helper | Runtime helper. |
| `project_settlement_intelligence.py` | active_helper | Settlement intelligence helper. |
| `project_shadow_challenger.py` | active_helper | Shadow challenger logic. |
| `project_shadow_watch_scoreboard.py` | active_helper | Shadow watch scoreboard. |
| `project_signal_quality.py` | active_helper | Signal quality helper. |
| `project_source_reliability.py` | active_helper | Source reliability logic. |
| `project_source_verification.py` | active_helper | Source verification logic. |
| `project_station_consensus.py` | active_helper | Station consensus helper. |
| `project_support_layer_rollout.py` | active_helper | Support-layer rollout helper. |
| `project_system_source_reliability_hardening.py` | active_helper | System/source hardening helper. |
| `project_temperature_truth.py` | active_helper | Temperature truth logic. |
| `project_thermal_core.py` | active_helper | Thermal core helper; high blast radius. |
| `project_trade_feed.py` | active_helper | Trade feed helper. |
| `project_trade_tickets.py` | active_helper | Trade ticket helper. |
| `project_trading.py` | active_helper | Trading logic helper; no cleanup move without guard tests. |
| `project_trading_console.py` | active_entrypoint | Trading console. |
| `project_wu_history_confirm.py` | active_helper | Weather Underground history/truth helper. |

## Cleanup Defaults

- `active_entrypoint`: keep old path; wrapper required before any migration.
- `active_helper`: keep old path until imports are mapped and tests cover migration.
- `legacy_referenced`: eligible for relocation only after `rg` confirms old path references and a wrapper is added.
- `legacy_unused`: eligible for archive after a second audit pass.
- `experiment`: move to `experiments/` or `scripts/research/` only after confirming no runner/systemd dependency.

# 03 Test Coverage

- Test files: `300`
- `tests/__init__.py`: `missing`
- Test mode: `operator`
- Test execution status: `PROFILED`
- Tests run: `unknown`

## Full Test Command

`operator profile only; run targeted pytest separately`

```text
Operator audit profile does not run the full test world. Use targeted pytest for listed thermal-core/feed/closeout tests, and --test-mode full only when the machine is intentionally reserved for it.
```

## Critical Path Coverage

- `ank`: `7` matching test files
  - `tests/test_ankara_manual_pilot_policy.py`
  - `tests/test_ankara_pilot_log.py`
  - `tests/test_ankara_recent_archive_repair.py`
  - `tests/test_ankara_settlement_refresh.py`
  - `tests/test_ltac_operational_readiness.py`
  - `tests/test_ltac_provider.py`
  - `tests/test_ltac_recent_sources.py`
- `tomorrow`: `1` matching test files
  - `tests/test_tomorrow_narrative_card.py`
- `pm`: `25` matching test files
  - `tests/test_austin_market_history_refresh.py`
  - `tests/test_dallas_market_history_refresh.py`
  - `tests/test_hong_kong_market_history_refresh.py`
  - `tests/test_hot_market_alerts.py`
  - `tests/test_los_angeles_market_history_refresh.py`
  - `tests/test_market_edge_study.py`
  - `tests/test_market_evidence_factory.py`
  - `tests/test_market_repricing.py`
  - `tests/test_milan_market_history_refresh.py`
  - `tests/test_nyc_market_history_refresh.py`
  - `tests/test_operator_daily_market_report.py`
  - `tests/test_paris_tmin_market.py`
  - `tests/test_paris_tmin_market_intelligence.py`
  - `tests/test_polymarket_account_position_importer.py`
  - `tests/test_polymarket_client.py`
  - `tests/test_polymarket_live_executor.py`
  - `tests/test_polymarket_monitor.py`
  - `tests/test_polymarket_position_signal_join.py`
  - `tests/test_polymarket_unknown_position_attribution_audit.py`
  - `tests/test_polymarket_weather_topology_watchdog.py`
- `status`: `5` matching test files
  - `tests/test_autonomous_status.py`
  - `tests/test_minute_runtime_health.py`
  - `tests/test_monitoring.py`
  - `tests/test_runtime_health.py`
  - `tests/test_source_health.py`
- `ltac_contract`: `3` matching test files
  - `tests/test_ltac_operational_readiness.py`
  - `tests/test_ltac_provider.py`
  - `tests/test_ltac_recent_sources.py`
- `ensemble`: `7` matching test files
  - `tests/test_ecmwf_ai_benchmark.py`
  - `tests/test_ecmwf_ai_deepening.py`
  - `tests/test_ensemble_deb_engine.py`
  - `tests/test_ensemble_operator_audit.py`
  - `tests/test_istanbul_free_ensemble_sources.py`
  - `tests/test_london_dual_temperature_ensemble.py`
  - `tests/test_polymeteo_2_0_ensemble_registry.py`

## Operator Profile Targets

- `tests/test_no_candidate_feed_watchdog.py`
- `tests/test_micro_live_closeout_resolver.py`
- `tests/test_source_thermal_movement_audit.py`
- `tests/test_thermal_core_candidate_generator.py`
- `tests/test_thermal_core_closeout_monitor.py`
- `tests/test_thermal_core_paper_order_simulator.py`
- `tests/test_thermal_core_feed_freshness_watchdog.py`
- `tests/test_thermal_core_post_peak_upper_no_live_readiness_audit.py`

## Test Isolation Risk

- WATCH: tests containing network/client patterns; verify they mock calls:
- `tests/test_all_city_no_probe_scanner.py`
- `tests/test_ankara_settlement_refresh.py`
- `tests/test_austin_market_history_refresh.py`
- `tests/test_auto_trading_bot.py`
- `tests/test_busan_readiness.py`
- `tests/test_chaos_resilience.py`
- `tests/test_city_reply_context.py`
- `tests/test_city_reply_detailed_presenter.py`
- `tests/test_city_reply_payload.py`
- `tests/test_city_trade_base_audit.py`
- `tests/test_dallas_market_history_refresh.py`
- `tests/test_decision_coverage_audit.py`
- `tests/test_external_vendor_probe.py`
- `tests/test_gamma_anchor.py`
- `tests/test_hong_kong_hko_history.py`
- `tests/test_hong_kong_market_history_refresh.py`
- `tests/test_iem_asos_backfill_fetcher.py`
- `tests/test_los_angeles_market_history_refresh.py`
- `tests/test_milan_market_history_refresh.py`
- `tests/test_nyc_market_history_refresh.py`
- `tests/test_operator_lessons_parser.py`
- `tests/test_paris_dual_readiness.py`
- `tests/test_paris_tmin_evidence_refresh.py`
- `tests/test_paris_tmin_market.py`
- `tests/test_paris_tmin_settlement_verification.py`
- `tests/test_polymarket_live_executor.py`
- `tests/test_polymeteo_2_0_edge_shadow.py`
- `tests/test_qrf_feature_logger.py`
- `tests/test_quant_intel.py`
- `tests/test_resolution_guard.py`
- `tests/test_runtime_health.py`
- `tests/test_seattle_market_history_refresh.py`
- `tests/test_settlement_passports.py`
- `tests/test_shadow_forward_snapshot_sync.py`
- `tests/test_shadow_learning_firehose.py`
- `tests/test_shenzhen_market_history_refresh.py`
- `tests/test_signal_alerter.py`
- `tests/test_strategy_risk_layer.py`
- `tests/test_system_source_reliability_hardening.py`
- `tests/test_thermal_core_paper_order_simulator.py`
- `tests/test_thermal_core_quote_enricher.py`
- `tests/test_wellington_market_history_refresh.py`
- `tests/test_wu_history_confirm.py`

# Live File Manifest

Last updated: 2026-05-05

This manifest is the operator-facing list of files and directories that matter
for the live Polymeteo weather bot. It is intentionally conservative.

## Live Entrypoints

- `polymeteo_unified.py`
- `scripts/run_polymeteo_unified.sh`
- `check_health.sh`
- `bot_minute_runtime.py`

## Live Runtime Support

- `project_paths.py`
- `project_config.py`
- `project_runtime.py`
- `bot_runtime_helpers.py`
- `bot_route_maps.py`
- `runtime_preview_gate.py`
- `telegram_weather_card.py`
- `card_renderers.py`
- `text_formatters.py`
- `city_reply_context.py`
- `city_reply_detailed_presenter.py`
- `city_reply_payload.py`
- `city_reply_presenter.py`
- `city_reply_semantic_adapter.py`

## Live / Operator Trading Surface

- `project_trade_feed.py`
- `project_trading.py`
- `project_manual_trading_operator_console.py`
- `project_product_control_layer.py`
- `project_shadow_watch_scoreboard.py`
- `project_source_verification.py`
- `project_system_source_reliability_hardening.py`

## Runtime-Owned Directories

These are generated/local and should not be manually moved while the bot is
running:

- `data/`
- `runtime/`
- `logs/`
- `reports/analysis/preview_gate_log.csv`
- `reports/analysis/preview_gate_history.csv`
- `reports/analysis/preview_gate_rollup.json`

## Evidence And Backtest Data

Preserve unless a dedicated migration adds compatible readers:

- `data/backtest_snapshots/*.jsonl`
- `data/forecasts/`
- `data/parallel_consensus_forecast_history.jsonl`
- `data/source_closeout_audit.jsonl`
- `data/trading_decisions_log.jsonl`
- `data/dry_run_ledger.jsonl`

## External Compatibility Symlinks

These paths are kept for old operators/docs, but their contents live outside the
Polymeteo workspace:

- `external/poly-market-backtesting`
- `trader`

## Safe To Archive With Tooling

Only archive these through `scripts/archive_runtime_artifacts.py`, never by hand:

- old `data/quarantine/` staging files;
- old disposable `runtime/` logs/caches that are not current heartbeat state;
- old empty or stale files under `logs/`.

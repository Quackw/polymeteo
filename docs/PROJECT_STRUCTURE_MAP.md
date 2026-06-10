# Project Structure Map

Last updated: 2026-05-12

## 2026-05-12 Review-Readiness Note

The repository root is still intentionally frozen for live Python refactoring,
but the freeze is now enforced with `config/root_python_allowlist.txt` instead
of a stale magic count. `scripts/project_structure_guard.py` fails when a new
root Python module appears without review.

Root-level research PDFs were moved back under `docs/research/papers/`, which is
ignored by Git. Durable paper takeaways stay in `docs/research/README.md`.

Use `scripts/project_quality_gate.sh` as the reviewer-facing pre-push/deploy
gate; it now runs root/local structure, root module status, repo hygiene, script
catalog, and package/reports cleanup guards before deploy smoke, with structure,
repo hygiene, module-status coverage, root wrapper target integrity,
root dependency migration visibility, script-catalog coverage, package cleanup
review, and reports retention governance configured to fail on detected issues
where a guard can be safely enforced.

## 2026-05-05 Safe Cleanup Note

The repository root remains frozen for live Python refactoring. A safe workspace
cleanup moved research PDFs into `docs/research/papers/` and old day-state
backup files into `backups/day_state/`. No live Python imports, runtime data
paths, or Telegram/card entrypoints were moved.

Use `docs/WORKSPACE_ORDER.md` as the practical operator map for future cleanup
work.

## FREEZE NOTICE

Root directory refactoring is frozen as of 2026-04-30 after the frontend purge. Priority is now Trading Readiness and Operator Console. No further files should be moved from the root without explicit architect approval and a live smoke run.

## Canonical Rule

The canonical workspace is the Git repository root resolved by `project_paths.BASE_DIR`.

Do not hardcode local absolute paths in code or documentation. All internal path routing should derive from `project_paths.BASE_DIR`, explicit `repo_root` parameters, or paths passed by tests/operators.

## Current Inventory

- Root Python files: **79**
- Non-allowlisted root Python files: **0**
- Total tracked Python files: **593**
- Current deployment smoke suite: **54 passed**
- Current full pytest suite: **1252 passed, 4 skipped**
- Import graph audit: **0 root-domain strongly connected cycles detected**

Package counts:

| Area | Python files | Current role |
| --- | ---: | --- |
| `forecast/` | 39 | Forecast math, derived forecast signals, airport/TAF helpers, narrative helpers. |
| `evidence/` | 22 | Source QC, source backtests, LLBG evidence packs, readiness/evidence helpers. |
| `market/` | 9 | Polymarket client/helpers, repricing, market evidence utilities. |
| `gates/` | 4 | Shadow/action/runtime gate helpers. |
| `db/` | 4 | Station/static provider mappings. |
| `monitoring/` | 2 | Alignment/data continuity monitoring helpers. |
| `trading/` | 4 | Shadow decision interface/readiness layer. |
| `analysis/` | 29 | Report-only audit helpers and static workspace analysis scripts. |
| `scripts/` | 180 | Explicit operator/audit/build scripts. |
| `tests/` | 217 | Unit and regression tests. |

## Live-Critical Root Entrypoints

These files stay in root unless a separate migration task proves safety with a dependency map, compatibility shim, targeted tests, full tests, and a live smoke run:

- `polymeteo_unified.py`: primary Telegram/weather runtime and orchestration.
- `night_runner.py`: nightly/autopilot orchestration.
- `project_config.py`: runtime configuration boundary.
- `project_paths.py`: canonical path routing boundary.
- `project_runtime.py`: shared runtime/network/Telegram helpers.
- `bot_minute_runtime.py`, `bot_runtime_helpers.py`, `bot_route_maps.py`: runtime snapshot/support surface.
- `monitor_ltac.py`, `monitor_llbg.py`, `monitor_ltfm.py`, `multi_monitor.py`: legacy/operator monitor entrypoints.

Runtime-facing support that is not necessarily an entrypoint but should remain root-stable for now:

- `telegram_weather_card.py`, `card_renderers.py`, `text_formatters.py`
- `city_reply_context.py`, `city_reply_detailed_presenter.py`, `city_reply_payload.py`, `city_reply_presenter.py`, `city_reply_semantic_adapter.py`
- `runtime_preview_gate.py`
- `project_temperature_truth.py`
- `project_trade_feed.py`
- `project_trading.py`

## Current Domain Boundaries

### `forecast/`

Contains pure or near-pure forecast helpers moved from root:

- Forecast math and utility layer: `project_weather.py`, `project_forecast_data.py`, `project_forecast_engine.py`.
- Derived signals: `project_nowcast.py`, `project_satellite.py`, `project_temperature_trajectory.py`, `project_early_warning.py`, `project_day_state.py`.
- Airport/TAF helpers: `project_airport_live.py`, `project_airport_truth.py`, `project_taf.py`, `project_upstream_metar.py`.
- Confidence/support/narrative helpers: `project_confidence*.py`, `project_model_signal.py`, `project_range_hint.py`, `project_historical_hint.py`, weather narrative modules.

Freeze note: do not move or rewrite `project_weather*`, `project_forecast_engine*`, or current source-QC dependencies again in this stabilization session.

### `evidence/`

Contains evidence, source quality, calibration, city-readiness, settlement-passport, and LLBG-specific reliability helpers.

Important current module: `evidence/project_source_qc.py`.

Freeze note: `project_source_qc*` is now in `evidence/` and should stay there until a separate source-contract task reviews all runtime/replay consumers.

### `market/`

Contains market client and market-evidence helpers. This is not live execution routing.

### `gates/`

Contains safety/shadow gate helpers. `runtime_preview_gate.py` remains root-stable for now.

### `db/`

Contains station and nearby station mappings. Some modules intentionally still depend on root runtime/config helpers.

### `monitoring/` and `trading/`

Contain shadow-mode observability and decision-preparation layers. These do not enable live trading execution.

### `analysis/`

Contains report-only audit helpers moved from root in the first low-risk cleanup batch:

- card clarity and temperature-range wording audit
- data pipeline speed/static artifact scan
- evidence flywheel/backtest freshness reports
- runtime-vs-preflight source diff
- autonomous cartography and hardening guardrail reports
- network readiness completion/repair packs
- calm-day "nothing happens" research report
- London EGLC readiness, dual-temperature shadow pack, settlement evidence factory, and safe autorun
- Decision Lab and historical weather-market research helpers
- Source quota guard, external vendor probes, Met Office London probe, and Istanbul free-source/model-calibration scouts
- LLBG model-bias and London PWS/METAR correlation one-off analysis scripts
- Paris night-low shadow helpers and nightly quality pack
- Green-control nightly shadow sweep

All moved modules derive repository paths from `project_paths.BASE_DIR`; they should stay report-only and must not become live runtime writers.

## Import Graph Audit

Current measured edges:

- Root to domain imports: **57**
- Domain to root imports: **58**
- Domain to domain imports: **36**
- Root-domain strongly connected components: **0**

This means the recent moves did not create detected import cycles between root modules and the new domain packages. The increase in domain-to-root/domain-to-domain edges is expected from the `analysis/` package importing `project_paths` and package-local analysis helpers being visible to tests.

Known domain-to-root dependencies to watch:

- `forecast.project_confidence_calibration*` still imports root verification modules.
- `evidence.project_source_backtest` still imports root backtest verification.
- `evidence.project_source_qc` still imports root station consensus.
- `market.project_market_*` still imports root trading helpers.
- `db.nearby_stations` and some market scanners still import root config/runtime helpers.
- Many modules intentionally import `project_paths`.

These are not current cycles, but they are migration-risk markers. Move them only in small batches with tests.

## No-Touch Zones

Do not move or rewrite root Python files in low-risk cleanup mode. The remaining root modules are frozen into two categories.

### NO_TOUCH

These files are live/runtime critical, filename-contract critical, Telegram/card facing, trading-feed facing, or part of active operator/truth/source memory. They must stay root-stable unless a separate architect-approved migration includes compatibility shims, full tests, and a live smoke run.

- `backtest.py`
- `edge_finder.py`
- `night_runner.py`
- `polymeteo_unified.py`
- `project_config.py`
- `project_paths.py`
- `project_runtime.py`
- `bot_minute_runtime.py`
- `bot_route_maps.py`
- `bot_runtime_helpers.py`
- `card_renderers.py`
- `telegram_weather_card.py`
- `text_formatters.py`
- `city_reply_context.py`
- `city_reply_detailed_presenter.py`
- `city_reply_payload.py`
- `city_reply_presenter.py`
- `city_reply_semantic_adapter.py`
- `ltac_canonical_surface.py`
- `ltac_provider.py`
- `ltac_status.py`
- `monitor_llbg.py`
- `monitor_ltac.py`
- `monitor_ltfm.py`
- `multi_monitor.py`
- `runtime_preview_gate.py`
- `project_trade_feed.py`
- `project_trading.py`
- `project_trading_console.py`
- `project_hot_market_alerts.py`
- `project_manual_trading_operator_console.py`
- `project_operator_console_product.py`
- `project_operator_dashboard.py`
- `project_product_control_layer.py`
- `project_active_trading_watchlist.py`
- `project_parallel_consensus.py`
- `project_shadow_challenger.py`
- `project_shadow_watch_scoreboard.py`
- `project_signal_quality.py`
- `project_temperature_truth.py`
- `project_resolution_guard.py`
- `project_wu_history_confirm.py`
- `project_source_reliability.py`
- `project_source_verification.py`
- `project_station_consensus.py`
- `project_system_source_reliability_hardening.py`
- `project_backtest_verification.py`
- `project_evidence_reports.py`
- `project_post_analysis.py`
- `project_performance.py`
- `project_moscow_live_archive.py`
- `project_settlement_intelligence.py`
- `project_explanations.py`
- `project_fix_next_cities.py`
- `project_monitoring.py`
- `project_nightly_decision.py`
- `project_nightly_system_audit.py`
- `project_support_layer_rollout.py`
- `project_paris_tmin_telegram.py`

### DEFERRED

These files may be future refactor candidates, but moving them now is intentionally deferred. Any future move needs an import map, compatibility shim if callers use the root import, targeted tests, full tests, structure guard, and live smoke-run approval.

- `project_ankara_manual_pilot_policy.py`
- `project_ankara_pilot_log.py`
- `project_ankara_recent_archive_repair.py`
- `project_ankara_settlement_refresh.py`
- `project_backtest_operations.py`
- `project_cloud_timing.py`
- `project_night_evidence_autopilot.py`
- `project_paris_dual_readiness.py`
- `project_paris_tmin_evidence_refresh.py`
- `project_paris_tmin_forecast_calibration.py`
- `project_paris_tmin_market.py`
- `project_paris_tmin_market_intelligence.py`
- `project_paris_tmin_settlement_verification.py`

## Refactor Scope Closed

The cleanup phase is closed. Future work should pivot to Trading Readiness and Operator Console. Root movement is no longer an active backlog item.

## Guard Commands

Run after every move batch:

```bash
PYTHONPYCACHEPREFIX=/private/tmp/polymeteo_pycache python3 -m unittest discover -s tests -p 'test_*.py'
python3 scripts/project_structure_guard.py
```

Expected guard outputs:

- `reports/analysis/project_structure_guard.md`
- `reports/analysis/project_structure_guard.csv`
- `reports/analysis/project_structure_guard.json`

## Migration Discipline

Root migration is frozen. The historical discipline below is retained for context only.

1. Propose a micro-batch.
2. Move only related low-risk modules.
3. Update internal and external imports.
4. Run targeted tests.
5. Run full tests.
6. Run structure guard.
7. Commit the batch separately.

No heroism. If a batch feels clever, it is probably too large.

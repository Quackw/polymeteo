# Project Structure Map

Last updated: 2026-06-13

## 2026-06-12 Phase 3 Structural Cleanup Note

Phase 3 structural cleanup is active for **root documentation and support
surface reduction only**. That means markdown/reference material can move under
`docs/` when all three conditions hold:

- the moved artifact is not a runtime/import contract;
- the old root path is preserved as a compatibility stub when needed;
- structure guards and smoke checks stay green after the move.

This does **not** reopen broad root Python refactoring. Root Python/runtime
surfaces remain frozen unless a separate dependency-aware migration proves
safety.

## 2026-06-13 Structural Release-Point Note

The current dependency-aware audit pass did **not** produce a new root
`project_*.py` migration batch:

- `root_module_dependency_migration_plan`: `planned_modules=0`
- `root_module_graph_migration_plan`: `planned_modules=0`
- `root_module_wrapper_lifecycle_plan`: `14` wrapper rows, all
  `guarded_docs_only`, `0` Python-import-blocked rows

So the active structural cleanup story is now:

- root runtime contracts are explicitly frozen;
- root compatibility wrappers are explicitly manifested;
- the legacy/experiment wrapper batch is complete;
- the next queue is quality-maintenance, not another blind root move.

The same rule now applies to root shell/operator entrypoints: keep the root
paths stable for operators, but move canonical shell logic under `scripts/bin/`
when the change is a pure compatibility-preserving extract.

## 2026-05-12 Review-Readiness Note

The repository root is still intentionally frozen for live Python refactoring,
but the freeze is now enforced with
`config/root_python_runtime_contracts.txt` and
`config/root_python_compatibility_wrappers.txt` instead of a stale magic count.
`scripts/project_structure_guard.py` fails when a new root Python module
appears without review.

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

Root **Python/runtime** refactoring is frozen as of 2026-04-30 after the
frontend purge. Priority is still Trading Readiness and Operator Console.
Docs-only root cleanup may continue when it preserves compatibility and passes
the structural/smoke guard set. No root Python/runtime file should be moved
without explicit architect approval and a live smoke run.

## Canonical Rule

The canonical workspace is the Git repository root resolved by `project_paths.BASE_DIR`.

Do not hardcode local absolute paths in code or documentation. All internal path routing should derive from `project_paths.BASE_DIR`, explicit `repo_root` parameters, or paths passed by tests/operators.

## Current Inventory

- Root Python files: **80**
- Root `project_*.py` files: **57**
- Non-allowlisted root Python files: **0**
- Total tracked Python files: **1614**
- Current structural quality gate: **`scripts/project_quality_gate.sh quick` passed**
- Current deploy smoke gate: **`scripts/polymeteo_deploy_smoke.sh` passed**
- Import graph audit: **0 root-domain strongly connected cycles detected**

Package counts:

| Area | Python files | Current role |
| --- | ---: | --- |
| `forecast/` | 42 | Forecast math, derived forecast signals, airport/TAF helpers, narrative helpers. |
| `evidence/` | 35 | Source QC, source backtests, truth/consensus helpers, readiness/evidence surfaces. |
| `market/` | 10 | Polymarket client/helpers, repricing, market evidence utilities. |
| `gates/` | 10 | Shadow/action/runtime gate helpers. |
| `db/` | 4 | Station/static provider mappings. |
| `monitoring/` | 3 | Alignment/data continuity monitoring helpers and operator console support. |
| `trading/` | 12 | Auto-bot, live readiness/execution, paper executor, and trade helper surfaces. |
| `analysis/` | 29 | Report-only audit helpers and static workspace analysis scripts. |
| `scripts/` | 180 | Explicit operator/audit/build scripts. |
| `tests/` | 217 | Unit and regression tests. |

## Remaining Root Runtime Contracts

After the current Phase 3 migration batches, the explicit root runtime-contract
manifest is down to three files:

- `polymeteo_unified.py`: primary Telegram/weather runtime and orchestration.
- `project_config.py`: runtime configuration boundary.
- `project_paths.py`: canonical path routing boundary.

Everything else in the root Python surface is now either a compatibility
wrapper or a deliberately frozen support/import boundary.

## Root-Stable Compatibility Surfaces

These root paths still stay stable for operators/importers, but their canonical
implementations already live elsewhere:

- `night_runner.py`: legacy/manual nightly orchestration compatibility wrapper;
  canonical implementation lives under `legacy/night_runner.py`.
- `project_runtime.py`: shared runtime/network/Telegram compatibility alias;
  canonical implementation lives under `core/project_runtime.py`.
- `bot_minute_runtime.py`, `bot_runtime_helpers.py`, `bot_route_maps.py`: runtime snapshot/support compatibility aliases.
- `monitor_ltac.py`, `monitor_llbg.py`, `monitor_ltfm.py`, `multi_monitor.py`: legacy/operator monitor compatibility wrappers whose implementations live under `legacy/`.

Runtime-facing support that is not necessarily an entrypoint but should remain root-stable for now:

- `telegram_weather_card.py`, `card_renderers.py`, `text_formatters.py`
- `city_reply_context.py`, `city_reply_detailed_presenter.py`, `city_reply_payload.py`, `city_reply_presenter.py`, `city_reply_semantic_adapter.py`
- `runtime_preview_gate.py`
- `project_temperature_truth.py`
- `project_trade_feed.py`
- `project_trading.py`
- `ltac_provider.py`, `ltac_status.py`, `ltac_canonical_surface.py`

Current evidence behind that freeze:

- `polymeteo_unified.py` still imports `bot_route_maps.py`,
  `bot_runtime_helpers.py`, `bot_minute_runtime.py`, `card_renderers.py`,
  `city_reply_payload.py`, `ltac_provider.py`, and `text_formatters.py`;
- `project_trade_feed.py` still imports `runtime_preview_gate.py`;
- `card_renderers.py` still imports `telegram_weather_card.py`,
  `city_reply_payload.py`, and `text_formatters.py`;
- the city reply and LTAC support clusters still have direct test and
  helper-chain consumers, even when their old root paths are now only
  compatibility aliases.

That means the current remaining root support surface is a dependency problem,
not a simple placement problem.

Update after the current Phase 3 batch:

- `runtime_preview_gate.py`
- `project_trade_feed.py`
- `project_trading.py`

now keep the old root paths only as compatibility module aliases, with their
implementations relocated under `gates/` and `trading/`.

- `project_operator_dashboard.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `analysis/`.

- `project_operator_console_product.py`
- `project_trading_console.py`

now keep the old root paths only as compatibility module aliases, with the
implementations relocated under `analysis/`.

- `project_product_control_layer.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `analysis/`.

- `project_operator_report.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `analysis/`.

- `project_settlement_intelligence.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `analysis/`.

- `project_shadow_challenger.py`
- `project_signal_quality.py`

now keep the old root paths only as compatibility module aliases, with their
implementations relocated under `analysis/`.

- `project_cloud_timing.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `analysis/`.

- `project_backtest_operations.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `analysis/`.

- `project_nightly_decision.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `analysis/`.

- `project_shadow_watch_scoreboard.py`

now keeps the old root path only as a compatibility module alias, with the
implementation relocated under `monitoring/`.

- `bot_route_maps.py`
- `bot_runtime_helpers.py`
- `bot_minute_runtime.py`
- `telegram_weather_card.py`
- `text_formatters.py`
- `card_renderers.py`

now keep the old root paths only as compatibility module aliases, with their
implementations relocated under `core/`.

The next controlled split candidate is now documented in
`docs/architecture/telegram_weather_card_owner_map.md`: the large card surface
should be split only behind the existing facade, starting from the lowest-risk
internal zones rather than by renaming the public module.

Current progress on that split:

- schema/fixtures contract moved to `core/telegram_card_contract.py`
- pure formatting/primitive helper zone moved to
  `core/telegram_card_primitives.py`
- low-risk scenario primitive helpers moved to
  `core/telegram_card_scenario_primitives.py`
- canonical scenario builder and confidence-calibration graph moved to
  `core/telegram_card_scenario.py`
- standard-card reasoning and hint visibility helpers moved to
  `core/telegram_card_standard_hints.py`
- standard-card field-builders moved to
  `core/telegram_card_standard_fields.py`
- market-reference / truth-note assembly helpers moved to
  `core/telegram_card_standard_assembly.py`
- standard text-render assembly helpers moved to
  `core/telegram_card_standard_render.py`
- quant/meaning/bucket-memory helpers moved to
  `core/telegram_card_quant_primitives.py`
- compact quant support helpers moved to
  `core/telegram_card_quant_support.py`
- `core/telegram_weather_card.py` remains the facade used by the old root alias
  and current runtime/test consumers
- preview-gate reporting/rendering helpers moved to
  `gates/runtime_preview_gate_reports.py`, while
  `gates/project_runtime_preview_gate.py` remains the gate facade
- preview-gate history/rollup/timeline state helpers moved to
  `gates/runtime_preview_gate_history.py`, while
  `gates/project_runtime_preview_gate.py` remains the gate facade
- preview-gate policy-row shaping and classification helpers moved to
  `gates/runtime_preview_gate_policy.py`, while
  `gates/project_runtime_preview_gate.py` remains the gate facade

- `city_reply_context.py`
- `city_reply_payload.py`
- `city_reply_semantic_adapter.py`
- `city_reply_presenter.py`
- `city_reply_detailed_presenter.py`

now keep the old root paths only as compatibility module aliases, with their
implementations relocated under `core/`.

- city reply presenter narrative/text helper zone moved to
  `core/city_reply_presenter_primitives.py`, while
  `core/city_reply_presenter.py` remains the presentation facade used by the
  old root alias and current tests
- city reply presenter risk/conflict helper zone moved to
  `core/city_reply_risk_primitives.py`, while
  `core/city_reply_presenter.py` remains the presentation facade and now sits
  below the large-module review threshold
- minute runtime source-health derivation helpers moved to
  `core/minute_runtime_source_health.py`, while
  `core/bot_minute_runtime.py` remains the runtime facade used by the old root
  alias and current tests
- minute runtime watchdog incident/state helpers moved to
  `core/minute_runtime_watchdog.py`, while
  `core/bot_minute_runtime.py` remains the runtime facade used by the old root
  alias and current tests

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

Contains safety/shadow gate helpers. `runtime_preview_gate.py` now keeps the
old root path only as a compatibility module alias, with the implementation
living under `gates/project_runtime_preview_gate.py`.

### `db/`

Contains station and nearby station mappings. Some modules intentionally still depend on root runtime/config helpers.

### `monitoring/` and `trading/`

Contain shadow-mode observability and decision-preparation layers. These do not enable live trading execution.

Update after the current Phase 3 batch:

- `project_trade_feed.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `trading/project_trade_feed.py`
- `project_hot_market_alerts.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `trading/project_hot_market_alerts.py`
- `project_micro_live_entries.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `trading/project_micro_live_entries.py`
- `project_trade_tickets.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `trading/project_trade_tickets.py`
- `project_auto_paper_executor.py` now keeps the old root path only as a
  compatibility module alias, with the implementation under
  `trading/project_auto_paper_executor.py`
- `project_auto_trading_bot.py` now keeps the old root path only as a
  compatibility module alias, with the implementation under
  `trading/project_auto_trading_bot.py`
- `project_polymarket_live_executor.py` now keeps the old root path only as a
  compatibility module alias, with the implementation under
  `trading/project_polymarket_live_executor.py`
- `project_trading.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `trading/project_trading.py`
- `project_wu_history_confirm.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `sources/project_wu_history_confirm.py`
- `project_temperature_truth.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `evidence/project_temperature_truth.py`
- `project_runtime.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `core/project_runtime.py`
- `project_thermal_core.py` now keeps the old root path only as a compatibility
  module alias, with the implementation under `core/project_thermal_core.py`
- `project_manual_trading_operator_console.py` now keeps the old root path only as a
  compatibility module alias, with the implementation under
  `monitoring/project_manual_trading_operator_console.py`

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
- `card_renderers.py`
- `text_formatters.py`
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
  wrapper -> `analysis/project_active_trading_watchlist.py`
- `project_parallel_consensus.py`
  wrapper -> `evidence/project_parallel_consensus.py`
- `project_shadow_challenger.py`
- `project_shadow_watch_scoreboard.py`
- `project_signal_quality.py`
- `project_temperature_truth.py`
- `project_resolution_guard.py`
  wrapper -> `gates/project_resolution_guard.py`
- `project_wu_history_confirm.py`
- `project_source_reliability.py`
  wrapper -> `evidence/project_source_reliability.py`
- `project_source_verification.py`
  wrapper -> `evidence/project_source_verification.py`
- `project_station_consensus.py`
  wrapper -> `evidence/project_station_consensus.py`
- `project_system_source_reliability_hardening.py`
  wrapper -> `analysis/project_system_source_reliability_hardening.py`
- `project_backtest_verification.py`
  wrapper -> `evidence/project_backtest_verification.py`
- `project_dry_run_recorder.py`
  wrapper -> `monitoring/project_dry_run_recorder.py`
- `project_evidence_reports.py`
  wrapper -> `evidence/project_evidence_reports.py`
- `project_post_analysis.py`
  wrapper -> `analysis/project_post_analysis.py`
- `project_performance.py`
  wrapper -> `analysis/project_performance.py`
- `project_moscow_live_archive.py`
- `project_settlement_intelligence.py`
- `project_explanations.py`
  wrapper -> `core/project_explanations.py`
- `project_fix_next_cities.py`
- `project_monitoring.py`
  wrapper -> `monitoring/project_monitoring.py`
- `project_nightly_decision.py`
- `project_nightly_system_audit.py`
  wrapper -> `analysis/project_nightly_system_audit.py`
- `project_support_layer_rollout.py`
  wrapper -> `gates/project_support_layer_rollout.py`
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

The broad root-Python cleanup phase is closed. Future work should pivot to
Trading Readiness and Operator Console, with only narrow compatibility-preserving
Phase 3 cleanup remaining for root docs/contracts and later dependency-aware
support-module review.

One safe exception already completed in this lane: the legacy monitor scripts
were moved under `legacy/` behind root compatibility wrappers, preserving old
entry/import paths while shrinking the root implementation surface.

That legacy lane now also includes one internal cleanup step:
`legacy/monitor_llbg_dashboard.py` owns the extracted LLBG dashboard/rendering
slice while `legacy/monitor_llbg.py` stays below the package review threshold.

Second safe exception completed in the same pattern: `backtest.py` and
`edge_finder.py` now keep the old root paths only as compatibility wrappers,
with their implementations moved under `legacy/`.

Third safe exception completed in the same pattern: the LTAC support trio
(`ltac_status.py`, `ltac_provider.py`, `ltac_canonical_surface.py`) now keeps
the old root paths only as compatibility module aliases, with implementations
moved under `core/`.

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

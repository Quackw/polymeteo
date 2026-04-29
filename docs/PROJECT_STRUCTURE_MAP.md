# Project Structure Map

Last updated: 2026-04-29

## Canonical Rule

The canonical workspace is the Git repository root resolved by `project_paths.BASE_DIR`.

Do not hardcode local absolute paths in code or documentation. All internal path routing should derive from `project_paths.BASE_DIR`, explicit `repo_root` parameters, or paths passed by tests/operators.

## Current Inventory

- Root Python files: **73**
- Non-allowlisted root Python files: **68**
- Domain/script/test Python files at top package level: **339**
- Full test suite after the latest stabilization commit: **777 passed, 4 skipped**
- Import graph audit: **0 root-domain strongly connected cycles detected**

Package counts:

| Area | Python files | Current role |
| --- | ---: | --- |
| `forecast/` | 31 | Forecast math, derived forecast signals, airport/TAF helpers, narrative helpers. |
| `evidence/` | 20 | Source QC, source backtests, LLBG evidence packs, readiness/evidence helpers. |
| `market/` | 9 | Polymarket client/helpers, repricing, market evidence utilities. |
| `gates/` | 4 | Shadow/action/runtime gate helpers. |
| `db/` | 4 | Station/static provider mappings. |
| `monitoring/` | 2 | Alignment/data continuity monitoring helpers. |
| `trading/` | 2 | Shadow decision interface/readiness layer. |
| `analysis/` | 28 | Report-only audit helpers and static workspace analysis scripts. |
| `scripts/` | 93 | Explicit operator/audit/build scripts. |
| `tests/` | 146 | Unit and regression tests. |

## Live-Critical Root Entrypoints

These files stay in root unless a separate migration task proves safety with a dependency map, compatibility shim, targeted tests, full tests, and a live smoke run:

- `polymeteo_unified.py`: primary Telegram/weather runtime and orchestration.
- `night_runner.py`: nightly/autopilot orchestration.
- `project_config.py`: runtime configuration boundary.
- `project_paths.py`: canonical path routing boundary.
- `project_runtime.py`: shared runtime/network/Telegram helpers.
- `bot_minute_runtime.py`, `bot_runtime_helpers.py`, `bot_route_maps.py`: runtime snapshot/support surface.
- `monitor_ltac.py`, `monitor_llbg.py`, `monitor_ltfm.py`, `multi_monitor.py`: legacy/operator monitor entrypoints.
- `polytrade_bot.py`: trading interface entrypoint.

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

Do not move or rewrite these areas in low-risk cleanup mode:

- `polymeteo_unified.py`
- `night_runner.py`
- `project_config.py`
- `project_paths.py`
- `project_runtime.py`
- Live provider/runtime/truth/daymax logic
- `project_temperature_truth.py`
- `runtime_preview_gate.py`
- Runtime state schemas and paths
- Settlement/truth contracts
- Trading execution/routing logic

## Safe Next Refactor Scope

Only consider low-risk helpers from:

- evidence report builders
- generated report/analysis helpers
- market evidence helpers that do not execute trades
- documentation/index helpers

Do not move a module if it:

- owns runtime state,
- writes or reads live file contracts,
- is a live entrypoint,
- is imported by `polymeteo_unified.py` and has broad side effects,
- participates in settlement/truth/daymax logic.

## Guard Commands

Run after every move batch:

```bash
PYTHONPYCACHEPREFIX=/private/tmp/polymeteo_pycache python3 -m unittest discover -s tests -p 'test_*.py'
python3 scripts/project_structure_guard.py
```

Expected guard outputs:

- `reports/analysis/project_structure_guard.md`
- `reports/analysis/project_structure_guard.csv`

## Migration Discipline

1. Propose a micro-batch.
2. Move only related low-risk modules.
3. Update internal and external imports.
4. Run targeted tests.
5. Run full tests.
6. Run structure guard.
7. Commit the batch separately.

No heroism. If a batch feels clever, it is probably too large.

# Polymeteo Project Map

Generated: 2026-05-11
Scope: repository and runtime inventory only. No trading behavior was changed.

## High-Level Shape

Polymeteo is now a multi-layer system:

1. Weather and source layer reads live weather, history, model forecasts, station consensus, and source quality.
2. Weather core and consensus layer turns weather/source data into day state, forecast buckets, confidence, boundary risk, and source agreement.
3. Market and strategy layer compares the weather view with Polymarket prices after the weather calculation.
4. Telegram/operator layer renders cards, buttons, manual shadow actions, and reports.
5. Replay/backtest layer evaluates historical behavior, Herbie model voice, NO/avoid, micro-live entries, and morning reports.

## Module Map

| Area | Main Files/Dirs | Role | Inputs | Outputs |
|---|---|---|---|---|
| Runtime bot | `polymeteo_unified.py`, `bot_minute_runtime.py`, `bot_runtime_helpers.py`, `project_runtime.py` | Main Telegram/runtime loop, station cards, callbacks, minute health, scheduling | `.env`, `data/day_state.json`, source snapshots, market data, runtime offsets | Telegram messages, `runtime/*`, `logs/*`, snapshot/audit rows |
| LTAC support | `ltac_provider.py`, `ltac_status.py`, `ltac_canonical_surface.py` | LTAC published-result normalization and support surface; root paths are compatibility aliases over `core/` implementations | LTAC current/live data artifacts, canonical published result, forecast input mirrors | LTAC snapshot dicts and published-surface payloads |
| Config/path layer | `project_config.py`, `project_paths.py`, `.env.example` | Loads env vars, project directories, data/log/runtime path helpers | `.env`, env overrides | Imported constants and normalized paths |
| Forecast/source layer | `forecast/`, `project_forecast_*`, `project_weather.py`, `project_source_*`, `evidence/` | Live observations, forecast parsing, station/source quality, WU/METAR/Open-Meteo/other source evidence | Weather APIs, archived CSV/JSONL, station configs | Forecast rows, source QC, day-state inputs, evidence reports |
| Consensus layer | `project_parallel_consensus.py`, `project_station_consensus.py`, `project_source_verification.py`, `project_temperature_truth.py`, `project_wu_history_confirm.py` | Combines multiple weather sources and checks truth/settlement consistency | Source data, closeout audit, WU/history, station rows | Consensus status, truth/passport records, source closeout audit |
| Weather core | `project_weather_core_*`, `scripts/*weather_core*`, `forecast/normal_bucket_probabilities.py`, `project_bucket_probability_surface.py` | Weather-only forecast, bucket probability, boundary risk, feature logging, calibration | Day state, source data, snapshots, feature logs | `data/weather_core_feature_log.jsonl`, scoreboards, bias corrections |
| Polymeteo 2.0 / Herbie | `scripts/polymeteo_2_0_herbie_*`, `scripts/polymeteo_2_0_bma_lite_weights.py`, `scripts/polymeteo_2_0_tooling_readiness.py` | Shadow model voice from GFS/GEFS/Herbie, T-window scoring, bias/trust reports | Herbie forecast rows, confirmed facts, scoreboards | Herbie JSONL rows, bucket probabilities, trust tables, readiness reports |
| Strategy/risk shadow layer | `scripts/polymeteo_2_0_strategy_risk_nightly.py`, `scripts/polymeteo_2_0_no_avoid_replay.py`, `scripts/polymeteo_2_0_today_strategy_desk.py`, `scripts/polymeteo_2_0_micro_live_replay.py`, `project_micro_live_entries.py` | Shadow-only YES/NO/WAIT/avoid analysis, fixed-risk replay, micro-live analysis | Candidate rows, market snapshots, facts, manual entries | `reports/analysis/polymeteo_2_0_*`, `data/polymeteo2_*`, morning-ready summaries |
| Market layer | `market/`, `project_trade_feed.py`, `trading/`, `scripts/quant_intel/` | Polymarket quotes, scanner utilities, trade-feed abstractions, liquidity analysis | Polymarket APIs/cache, operator links, market snapshots | Market rows, evidence reports, scanner outputs |
| Operator/manual learning | `project_operator_*`, `core/operator_lessons_parser.py`, `data/operator_shadow_trades.jsonl` | Manual button actions, operator lesson parsing, casebook learning | Telegram callbacks, user-provided snippets/screenshots, market links | Operator shadow rows, lesson reports, case studies |
| Replay/backtest | `scripts/backtest_engine.py`, `backtest.py`, `project_backtest_*`, `analysis/weather_market_backtest.py`, `data/backtest_snapshots/` | Backtests, historical replay, verification, temperature strategy replay; root `backtest.py` is now a compatibility wrapper over `legacy/backtest.py` | Snapshot JSONL, archives, market/fact rows | Backtest reports, replay scoreboards |
| Reports/radars | `reports/analysis/`, `scripts/*report*`, `scripts/*radar*`, `scripts/polymeteo_2_0_morning_strategy_risk_report.py` | Human-readable and machine-readable reports | JSONL history, scoreboards, strategy outputs | Markdown/JSON/CSV reports |
| Monitoring/ops | `monitoring/`, `scripts/verify_data_flow.py`, `scripts/data_retention_job.py`, `night_runner.py`, `check_health.sh` | Runtime checks, data continuity, retention, operational scripts | Runtime files, data dirs, logs | Health reports, retention actions, ops summaries |
| Tests | `tests/` | Unit/smoke coverage across project modules | Python modules, fixtures, sample data | pytest results |
| Docs | `docs/` | Architecture, governance, workflow, audit docs | Project decisions and audit output | Markdown project knowledge base |

## Runtime Data Flow

1. Weather/source fetchers update live source observations and day state.
2. Consensus/source verification reads those observations and classifies source agreement.
3. Weather core builds a weather-only forecast and feature rows.
4. Market layer provides prices only after weather probabilities exist.
5. Strategy/risk layer compares weather view against price and writes shadow-only candidates/replay.
6. Telegram cards display the compact result and operator controls.
7. Nightly/morning scripts close out facts, update scoreboards, and produce reports.

## Important Runtime Directories

| Directory | Current Role | Audit Note |
|---|---|---|
| `data/` | Source truth, JSONL feature logs, dry-run logs, shadow candidates, backtest snapshots | Large and important. Do not delete. Needs schema/retention rules. |
| `reports/analysis/` | Derived reports, scoreboards, large analysis CSV/JSON/MD outputs | Contains some very large generated files. Should stay generated, not hand-edited. |
| `runtime/` | Bot offsets, locks, transient operational state | Ignored by git. Keep ephemeral. |
| `logs/` | Bot and script logs | Ignored by git. Keep ephemeral/rotated. |
| `.venv*`, `.venv-ltac`, `.venv_ltac`, `.venv_ecmwf_ai` | Local environments | Ignored, but physically inside repo tree. This slows scans and increases visual clutter. |
| `archive/`, `legacy/` | Historical/legacy material | Should not be used by live runtime unless explicitly documented. |
| `external/poly-market-backtesting`, `trader` | External workspaces | Ignored by git. Treat as external dependencies/workspaces, not live code. |

## Duplicated Or Potentially Legacy Areas

| Area | Evidence | Recommendation |
|---|---|---|
| Legacy monitors | `monitor_llbg.py`, `monitor_ltfm.py`, `monitor_ltac.py`, `multi_monitor.py` duplicate bot-like Telegram/fetch logic | Root paths are now compatibility wrappers; implementations live under `legacy/`. Do not merge with live bot without tests. |
| Path handling | `project_paths.py` exists, but many modules still use direct `Path("data/...")` / `Path("reports/...")` | Standardize new code on `data_file`, `runtime_file`, `log_file`. Migrate old code gradually. |
| IO/helpers | Many duplicate `_safe_float`, `read_json`, `write_csv`, `write_jsonl`, `now_utc` functions | Create a small shared IO/number/time helper module after audit, then migrate low-risk scripts first. |
| Strategy reports | Many `scripts/polymeteo_2_0_*` scripts write overlapping reports | Keep, but document dependency order and canonical outputs. |
| Shadow-mode naming | Several old `SHADOW_*` meanings coexist | Define active shadow contracts in one doc/table and deprecate old names explicitly. |

## Current Live Boundaries

The following areas must remain behavior-frozen unless there is a separate trading-specific task:

- YES/NO/WAIT decision thresholds.
- Risk sizing, stake sizing, stop/TP logic.
- Settlement-source priority and final-fact logic.
- Telegram callback actions that can affect live behavior.
- Any path that writes to real trade execution state.

# Project Inventory v2

Generated: 2026-04-28

Mode: safety-first shell audit. This inventory is intentionally conservative: it classifies and reduces cognitive noise without moving live modules or mutating runtime contracts.

## Executive Map

| Area | Category | Evidence | Recommendation |
|---|---|---:|---|
| `polymeteo_unified.py` | LIVE_CORE | primary Telegram/runtime orchestration, imports 40+ local modules | no-touch; do not split in cleanup phase |
| root `project_*.py` modules | MIXED | 123 root `project_*.py`; many imported by live bot/tests | classify by domain; migrate later with wrappers |
| `monitoring/` | MONITORING | health/readiness files plus new alignment metrics | keep; future home for source/alignment monitors |
| `trading/` | TRADING_FUTURE | shadow decision layer; no execution override | keep; future home for manual/paper/live execution shell |
| `data/` | RUNTIME_SUPPORT/EVIDENCE/ARCHIVE | ~483 MB; raw archives, runtime jsonl, backtest snapshots | do not move blindly; introduce semantic buckets later |
| `reports/` | ANALYSIS/ARCHIVE | ~126 MB; `reports/analysis` ~110 MB | add index/current/archive shell; move only after theme review |
| `external/` | LOCAL_HEAVY | ~6.2 GB, mostly `external/poly-market-backtesting/data` | keep out of daily working mental model; manifest before relocation |
| `trader/` | LOCAL_HEAVY/TRADING_FUTURE candidate | ~113 MB, mostly its own `.venv` | classify separately before reuse; do not import into live flow yet |
| cache dirs | TRASH_CANDIDATE | `.pycache*`, `*.pyc` | safe cleanup |

## Live Core Map

No-touch live entrypoints and runtime contract holders:

- `polymeteo_unified.py`: primary orchestration for station polling, forecast decision, Telegram routing, snapshots, market odds, safety gates.
- `project_config.py`: environment/config surface.
- `project_paths.py`: data/log/runtime path resolver.
- `project_runtime.py`: network/Telegram/runtime primitives.
- `project_trade_feed.py`: canonical live export surface for trade-oriented consumers.
- `runtime_preview_gate.py`: preview gate outputs.
- `bot_route_maps.py`: command/callback routing.
- `project_temperature_truth.py`: canonical truth/settlement safety contract.
- `project_resolution_guard.py`: settlement/source guard.
- `project_wu_history_confirm.py`: WU settlement confirmation support.
- `project_forecast_engine.py`, `project_forecast_data.py`, `project_confidence.py`, `project_weather.py`, `project_taf.py`: forecast core.
- `project_parallel_consensus.py`, `monitoring/alignment_metrics.py`, `trading/decision_interface.py`: shadow-only future trading integration; no live override.

## Imported By Live Bot

`polymeteo_unified.py` directly imports:

`bot_route_maps`, `monitoring.alignment_metrics`, `project_airport_live`, `project_airport_truth`, `project_anomalies`, `project_backtest_verification`, `project_confidence`, `project_config`, `project_day_state`, `project_early_warning`, `project_evidence_reports`, `project_explanations`, `project_forecast_data`, `project_forecast_engine`, `project_forecast_safety`, `project_historical_hint`, `project_hot_market_alerts`, `project_model_signal`, `project_moscow_live_archive`, `project_nowcast`, `project_parallel_consensus`, `project_paris_tmin_telegram`, `project_paths`, `project_performance`, `project_post_analysis`, `project_range_hint`, `project_regimes`, `project_resolution_guard`, `project_runtime`, `project_satellite`, `project_source_qc`, `project_source_reliability`, `project_source_verification`, `project_station_consensus`, `project_support_layer_rollout`, `project_taf`, `project_temperature_trajectory`, `project_temperature_truth`, `project_tomorrow_narrative`, `project_trade_feed`, `project_trading`, `project_upstream_metar`, `project_weather`, `project_wu_history_confirm`, `trading.decision_interface`.

Conclusion: root module migration is high-risk unless done in small batches with compatibility wrappers.

## Directory Inventory

| Path | Size | Primary category | Live relevance | Recommendation |
|---|---:|---|---|---|
| `external/` | ~6.2 GB | LOCAL_HEAVY | no direct live import observed; used by research/backtesting paths | manifest and consider moving to `local_artifacts/external/` later |
| `data/` | ~483 MB | RUNTIME_SUPPORT/EVIDENCE/ARCHIVE | high; contains live persistence and evidence | no blind moves |
| `reports/` | ~126 MB | ANALYSIS/ARCHIVE | low runtime, high project-memory value | index and split current/archive gradually |
| `trader/` | ~113 MB | LOCAL_HEAVY/TRADING_FUTURE | not part of current live bot | separate verdict before reuse |
| `.venv_ltac/`, `.venv-ltac/`, `.venv_ecmwf_ai/` | ~511 MB combined | LOCAL_HEAVY | local env only | keep local, never commit |
| `logs/` | ~22 MB | RUNTIME_SUPPORT | runtime diagnostics | rotate later, do not delete current logs blindly |
| `runtime/` | ~8.9 MB | RUNTIME_SUPPORT | live/export state | no-touch |
| `scripts/` | ~2 MB | ANALYSIS/RUNTIME_SUPPORT | many builders/audits | classify by domain before moving |
| `tests/` | ~1.1 MB | RUNTIME_SUPPORT | regression safety | keep |
| `.pycache*` | ~3.4 MB | TRASH_CANDIDATE | none | safe delete |
| `monitoring/` | ~40 KB | MONITORING | live/shadow observability | keep |
| `trading/` | ~20 KB | TRADING_FUTURE | shadow decision layer | keep |
| `config/`, `models/`, `ops/`, `docs/` | small | CONFIG/DOCS/OPS | support | keep |

## Data Inventory

| Pattern | Role | Written by live? | Read by live? | Safe to move now? | Retention |
|---|---|---:|---:|---:|---|
| `data/source_verification.jsonl` | verification/evidence | yes/analysis | yes/analysis | no | keep |
| `data/parallel_consensus_forecast_history.jsonl` | shadow consensus history | yes | analysis | no | keep |
| `data/alignment_metrics_*.jsonl` | shadow alignment monitor | yes | dashboard | no | keep |
| `data/trading_decisions_log.jsonl` | shadow decision log | yes | dashboard/audit | no | keep |
| `data/trading_consensus_dashboard.json` | dashboard output | yes | operator | no | keep |
| `data/backtest_snapshots/` | replay/backtest evidence | maybe | analysis | no | keep/archive later |
| `data/london/raw/`, `data/ltac/raw/`, `data/moscow/raw/`, `data/llbg/raw/` | raw historical archives | no live write | analysis/readiness | not now | keep |
| `data/live/` | live LTAC/runtime surfaces | yes | yes | no | keep |
| `data/quarantine/` | quarantined data | no | analysis | not now | review later |

## Reports Inventory

| Path | Role | Recommendation |
|---|---|---|
| `reports/analysis/` | active + historical analysis mixed together | create theme index; later move old stable reports to `reports/archive/analysis/` |
| `reports/audit/` | project health audit | keep as reference |
| `reports/ensemble/` | source/model exploration | keep; archive old dated source probes later |
| `reports/archive/` | already archival | keep |
| `reports/tests/` | test result notes | keep current, archive stale |
| top-level `reports/*.md` | current architecture/runbook docs mixed with older docs | index with `reports/index.md` |

## Python Domain Grouping

| Domain | Examples | Imported by live? | Migration risk | Action |
|---|---|---:|---|---|
| Live forecast/runtime | `project_forecast_*`, `project_runtime.py`, `project_trade_feed.py`, `project_temperature_truth.py` | yes | high | no move now |
| Telegram/card narrative | `project_explanations.py`, `project_tomorrow_narrative.py`, `project_paris_tmin_telegram.py`, `text_formatters.py` | yes | high | no move now |
| Monitoring/source quality | `project_source_*`, `project_system_source_reliability_hardening.py`, `monitoring/*` | partial | medium | future batch |
| Market/evidence | `project_polymarket_client.py`, `project_market_*`, `project_paris_tmin_*`, `project_london_*` | partial | medium | future batch |
| City-specific research | `project_llbg_*`, `project_ankara_*`, `project_moscow_*`, `project_london_*` | mostly tests/scripts | medium | future batch |
| Trading future | `trading/*`, `project_trading_console.py`, `polytrade_bot.py` | partial | medium | keep isolated |
| One-off analysis | many `project_*_audit`, `scripts/build_*` | no/low | low | can move after test inventory |

## No-Touch Zones

- `polymeteo_unified.py` behavior and imports.
- Runtime state schemas under `runtime/` and active `data/*.jsonl/json`.
- Settlement/truth contracts.
- Telegram routing and command maps.
- `external/` and `trader/` until manifests and rollback plan are approved.
- Historical raw archives until a retention policy exists.

## Trash Candidates

Confirmed low-risk:

- `.pycache/`
- `.pycache_tmp/`
- `.pycache_local/`
- `*.pyc`
- `*.pyo`

Not trash without review:

- `logs/runtime.log`
- `data/backtest_snapshots/*`
- raw archives
- old reports
- `external/`
- `trader/`

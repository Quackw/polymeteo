# Active Runtime Map

Status: operational reference refreshed from Server68 and Server174 on
`2026-08-27T06:50Z`.

This document is a map, not a permission change. It does not enable live trading,
change risk limits, change Telegram behavior, or modify settlement/truth logic.

## Canonical Paths

| Surface | Path | Status | Notes |
|---|---|---|---|
| Local canonical workspace | `/Users/mac/Projects/polymeteo` | active | Git root used for development and tests. |
| Local compatibility path | `/Users/mac/Documents/Погода` | active alias | Convenience path that resolves to the canonical workspace. |
| Server174 active code | `/opt/polymeteo_releases/current` | active symlink | Resolves to the installed immutable release used by `polymeteo-executor.service`. |
| Server174 shared state | `/opt/polymeteo_executor/data`, `/opt/polymeteo_executor/runtime` | active | Writable state consumed/published by the active release; not the canonical code identity. |
| Planned prod/staging templates | `/opt/polymeteo/prod/app`, `/opt/polymeteo/staging/app` | template only | Keep as deployment-plan material until a separate migration is approved. |

## Active VPS Services

| Unit | Status | Role | Safety boundary |
|---|---|---|---|
| `polymeteo-executor.service` | active on Server174 | Main collector from `/opt/polymeteo_releases/current`; shared data/runtime remain under `/opt/polymeteo_executor`. | Collector-only, strategy surfaces disabled, live/orders/Telegram off. |
| `polymeteo-paper-outcome-observer.service` | active on Server174 | Read-only paper outcome observer. | No live/order authority. |
| `polymeteo-strict-window-observer.service` | active on Server174 | Read-only strict-window observer. | No live/order authority. |
| `polymeteo-resource-growth-radar.timer` | active on Server174 | Samples executor memory/restarts and bounded file-growth policies every five minutes. | Read-only; CPU 10%, RAM 128 MB, no network access. |
| `polymeteo-executor-autobot.service` | masked | Legacy automation surface. | Must remain masked. |
| `polymeteo-weather-observer.service` | masked | Superseded observer surface. | Must remain masked. |
| `weather-hunt.service` | masked on Server174 | Server68-owned runtime name. | Must never run on Server174. |
| `polymeteo-vps-health.timer` | masked | Superseded by current dead-man/minute-state health surfaces. | Do not infer current health from its old report. |

## Scheduler Ownership On Server174

Server174 currently has two scheduler surfaces. Both must be inspected before
declaring its topology complete:

- `13` active systemd timers for state publication, dead-man/Cloudflare
  health, bounded forecast compute, context refresh, journal archive, storm
  context and the canonical resource-growth observer;
- `9` root-crontab entries for the read-only market-inertia quote/passport
  observers and their bounded regional pre-open loops.

The cron observers are registered in
`config/server174_root_crontab_manifest_v1.json` and checked by
`scripts/audit_server174_root_crontab.py`. The former second ten-minute writer
for `weather_market_inertia_fast_quote_radar` was removed after its wider
read-only capture arguments were preserved inside the serialized daytime
runner. Root-crontab ownership is therefore `PROVEN`; this does not silently
promote the separate systemd scheduler surface or trading readiness.

Guardrails on the active executor:

- `POLYMETEO_LIVE_TRADING_ENABLED=false`
- `POLYMETEO_AUTO_BOT_ENABLED=false`
- `POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false`
- `POLYMETEO_COLLECTOR_ONLY=true`
- `POLYMETEO_DISABLE_STRATEGY_SURFACES=true`
- `POLYMETEO_TELEGRAM_LISTENER_ENABLED=false`
- `POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false`

## Active Boards In The Current Money/Weather-Brain Surface

These are the boards the current heartbeat/watch flow treats as active operational evidence.

### Health And Freshness

- `reports/analysis/vps_health_board.json`
- `monitoring/live_status.json`
- `reports/analysis/weather_core_watch_evidence_freshness_board.json`
- `reports/analysis/weather_core_watch_evidence_queue.json`

### Weather Brain Core

- `reports/analysis/weather_brain_decision_board.json`
- `reports/analysis/weather_brain_truth_audit.json`
- `reports/analysis/weather_brain_gap_repair_board.json`
- `reports/analysis/weather_brain_go_no_go_control_board.json`
- `reports/analysis/weather_brain_quality_repair_action_board.json`
- `reports/analysis/weather_brain_intraday_replay.json`

### Paper And Filter Policy

- `reports/analysis/weather_brain_paper_trade_simulator.json`
- `reports/analysis/weather_brain_supported_closeout_diagnostic_board.json`
- `reports/analysis/weather_brain_soft_support_control_board.json`
- `reports/analysis/weather_brain_parallel_hardening_board.json`
- `reports/analysis/weather_brain_city_entry_timing_board.json`
- `reports/analysis/weather_brain_strict_paper_signal_board.json`
- `reports/analysis/weather_brain_strict_paper_telegram_watcher.json`
- `docs/WEATHER_BRAIN_FILTER_POLICY.md`

### Calibration And Source Reliability

- `reports/analysis/weather_brain_calibration_source_scoring_board.json`
- `reports/analysis/weather_brain_calibration_hardening_board.json`
- `reports/analysis/weather_brain_source_reliability_drilldown_board.json`
- `reports/analysis/weather_brain_probability_repair_board.json`
- `reports/analysis/weather_brain_settlement_city_verification_board.json`
- `reports/analysis/weather_brain_consensus_vs_primary_shadow_board.json`

### Market/Strategy Diagnostics

- `reports/analysis/core_vs_market_board.json`
- `reports/analysis/core_strategy_city_alignment_board.json`
- `reports/analysis/weather_brain_strategy_alignment_board.json`
- `reports/analysis/early_entry_control_board.json`
- `reports/analysis/weather_core_helicopter_promotion_matrix.json`
- `reports/analysis/weather_core_paper_first_simulator.json`

## Explicitly Not In Scope For Cleanup

- Splitting `polymeteo_unified.py`.
- Renaming live/paper runners.
- Deleting legacy monitor scripts.
- Changing core forecast/trading gates.
- Changing Telegram/live watcher behavior.
- Changing settlement/truth logic.
- Changing active VPS systemd paths.

## Smoke Commands

Use these short local smokes before/after safe cleanup work:

```bash
bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

They run the money/weather-brain surface and runner safety tests only. They are
not a full project test.

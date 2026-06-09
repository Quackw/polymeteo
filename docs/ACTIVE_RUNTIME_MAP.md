# Active Runtime Map

Status: operational reference for the current Polymeteo executor surface.

This document is a map, not a permission change. It does not enable live trading,
change risk limits, change Telegram behavior, or modify settlement/truth logic.

## Canonical Paths

| Surface | Path | Status | Notes |
|---|---|---|---|
| Local canonical workspace | `/Users/mac/Projects/polymeteo` | active | Git root used for development and tests. |
| Local compatibility path | `/Users/mac/Documents/Погода` | active alias | Convenience path that resolves to the canonical workspace. |
| VPS executor workspace | `/opt/polymeteo_executor` | active | Current server runtime path. |
| Planned prod/staging templates | `/opt/polymeteo/prod/app`, `/opt/polymeteo/staging/app` | template only | Keep as deployment-plan material until a separate migration is approved. |

## Active VPS Services

| Unit | Status | Role | Safety boundary |
|---|---|---|---|
| `polymeteo-executor.service` | active on VPS | Main executor/service wrapper. | Do not change from cleanup tasks. |
| `polymeteo-executor-autobot.service` | active on VPS | Runs the current automation loop in guarded mode. | Cleanup must not enable live orders or change risk flags. |
| `polymeteo-vps-health.timer` | active on VPS | Runs the lightweight VPS health board every 5 minutes. | Read-only health artifact only. |
| `polymeteo-vps-health.service` | timer-triggered | Writes `reports/analysis/vps_health_board.*`. | No restarts, no orders, no live flag changes. |

## Active Runner

| Runner | Path | Status | Notes |
|---|---|---|---|
| Thermal core live micro runner | `scripts/thermal_core_live_micro_runner.sh` | active operational runner | Name is legacy/live-adjacent, but the runner exports live-disabled safeguards by default. |

Guardrails at runner startup:

- `POLYMETEO_LIVE_TRADING_ENABLED=false`
- `POLYMETEO_AUTO_BOT_MODE=shadow`
- `POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false`
- legacy early executors, auto bot, near-deal alerts, upper-NO combined alerts, and live fill alerts run only behind explicit env flags.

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

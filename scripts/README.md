# Scripts Map

This directory contains active operational scripts, read-only boards, one-off
research tools, and legacy/manual helpers. This map is for cleanup and operator
orientation only.

## Active Runner

| Script | Role | Notes |
|---|---|---|
| `thermal_core_live_micro_runner.sh` | Active VPS operational runner | Name is live-adjacent, but runner defaults keep live trading disabled. See `docs/THERMAL_CORE_LIVE_MICRO_PHASES.md`. |
| `money_weather_brain_smoke.sh` | Short local smoke suite | Runs the current money/weather-brain cleanup surface tests. |
| `runner_safety_smoke.sh` | Runner safety smoke suite | Checks runner live-disabled defaults and Telegram gate/watch-only safety tests. |

## Active Weather Brain Boards

These are active read-only board producers used by the current supported/soft
paper lane, Telegram gate discipline, and go/no-go monitoring.

- `weather_brain_decision_board.py`
- `weather_brain_truth_audit.py`
- `weather_brain_gap_repair_board.py`
- `weather_brain_paper_trade_simulator.py`
- `weather_brain_city_entry_timing_board.py`
- `weather_brain_strict_paper_signal_board.py`
- `weather_brain_strict_paper_telegram_watcher.py`
- `weather_brain_supported_closeout_diagnostic_board.py`
- `weather_brain_soft_support_control_board.py`
- `weather_brain_parallel_hardening_board.py`
- `weather_brain_calibration_source_scoring_board.py`
- `weather_brain_calibration_hardening_board.py`
- `weather_brain_intraday_replay.py`
- `weather_brain_source_reliability_drilldown_board.py`
- `weather_brain_probability_repair_board.py`
- `weather_brain_settlement_city_verification_board.py`
- `weather_brain_consensus_vs_primary_shadow_board.py`
- `weather_brain_go_no_go_control_board.py`

## Shared Board Helpers

| Script | Role |
|---|---|
| `board_io.py` | Small shared helpers for JSON/Markdown/CSV board IO and `safe_float`. |
| `weather_brain_soft_support_helpers.py` | Pure helper/render layer for `weather_brain_soft_support_control_board.py`; keeps the active board path stable while extracting non-runner logic. |

Use `board_io.py` only where behavior matches the existing board exactly. Do not
bulk-refactor all boards at once.

## One-Off Research And Audit Scripts

Scripts with prefixes like `build_`, `probe_`, `refresh_`, `audit_`, and many
city-specific files are mostly research, backfill, or historical analysis tools.
They may be valuable, but they are not automatically part of the active runtime
unless listed in the runner or active runtime map.

Examples:

- `build_*_readiness.py`
- `probe_*_wu_web_settlement.py`
- `refresh_*_market_history.py`
- `*_audit.py`
- `*_backtest.py`

## Legacy Or Manual Scripts

Keep these frozen unless a dedicated migration task says otherwise:

- root-level `monitor_llbg.py`, `monitor_ltac.py`, `monitor_ltfm.py`, `multi_monitor.py`
- `legacy/polytrade_bot.py`
- old local/systemd templates under `ops/ltac/`

## Cleanup Rules

- Do not delete legacy/manual scripts during operational cleanup.
- Do not rename active runners during cleanup.
- Do not change core forecast/trading gates from scripts cleanup.
- Do not change Telegram/live watcher behavior from scripts cleanup.
- Prefer small helper extraction with targeted tests over broad rewrites.

# EPWA / LTAC Quality Hold Operator Wait - 2026-06-18

## Scope

This note records the current `EPWA` and `LTAC` quality-hold state after the
2026-06-18 08:00Z VPS verification.

## Safety

- Live trading was not enabled.
- Risk limits were not changed.
- Orders were not placed.
- Telegram/live gates were not weakened.

## Current State

- VPS health: `ok`.
- Source quality execution: `rows=1`, `still_blocked=0`, `ready=0`.
- Strict paper signal board: `rows=161`, `candidates=0`.
- Go/no-go:
  - `stage=collecting_supported_rows`
  - `verdict=hold_quality_repairs`
  - `strict_supported_rows=0`
  - `soft_supported_rows=0`
  - `money_allowed_by_this_report=false`
  - `real_orders_sent=0`
- Strict Telegram watcher:
  - `selected=0`
  - `sent=0`
  - `failed=0`
  - `enabled=False`

## Why EPWA Is Held

`EPWA` is not a strict paper candidate. It is current quality-repair context.

Current rows show:

- `go_no_go_watch`: `post_timing:source_runtime_repair_after_window`
- `current_probability_context`: core probability still too low /
  `strategy_core_not_ready`, with refreshed current-day Herbie/model surface.
- `brain_gap_repair`: `pending_truth;surface_too_broad`.
- `forecast_calibration`: `systematic_underforecast; quality=needs_penalty_or_review`.
- `calibration_hardening`: shadow confidence-cap evidence only.

The current strict signal rows keep `EPWA` read-only/watch-only:

- city timing status: `sniper_window_watch`
- paper timing label: `watch_only`
- preflip candidate core confidence: `core_confidence_high`
- strict candidate: none

## Why LTAC Is Held

`LTAC` is also not a strict paper candidate. It is current quality-repair
context.

Current rows show:

- `go_no_go_watch`: `post_timing:source_runtime_repair_after_window`
- `current_probability_context`: core probability still too low, with refreshed
  current-day Herbie/model surface.
- `brain_gap_repair`:
  `pending_truth;runner_up_too_close;source_advisory_watch;surface_too_broad`.
- `forecast_calibration`: `systematic_underforecast; quality=needs_penalty_or_review`.
- `calibration_hardening`: shadow confidence-cap evidence only.

The current strict signal rows keep `LTAC` read-only/watch-only:

- city timing status: `sniper_window_watch`
- paper timing label: `watch_only`
- preflip candidate core confidence: `core_confidence_high`
- strict candidate: none

## Operator Conclusion

This is a correct quality hold, not a broken paper chain.

The system is refusing paper/TG promotion because current quality evidence is
not ready: source/runtime context needs post-window review, truth rows are still
pending, probability surfaces remain weak or too broad, and calibration is
shadow-only. Keep both cities review-only until a fresh board refresh shows
closed truth, stronger source/runtime context, tighter surface quality, and
paper candidates passing the existing strict gates.

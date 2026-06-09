# Weather Brain Filter Policy

Updated: 2026-06-08

This note records the current operator decision for weather-brain trade filters.
It is a reminder and policy reference, not a live-trading permission.

## Core Decision

Keep Telegram/live strict. Expand paper evidence only.

The goal is to avoid sitting blind with no evidence while still preventing weak,
early, source-broken, or overconfident signals from reaching Telegram or live
decision paths.

## Hard Gates

These remain hard blocks for Telegram/live and should not be weakened casually:

- active P0/P1 weather-brain repair;
- source block or unresolved source conflict;
- missing/stale bucket;
- missing/stale price;
- broken truth or local-date mismatch;
- city quarantine;
- no local date;
- not fresh entry window for Telegram;
- not `strategy_core_ready` for Telegram.

## Soft Paper Only

The following can be collected as `paper_sim_weather_supported_soft`, not as
Telegram/live candidates:

- `pre_peak_stall_upper_NO`, side `NO`;
- fresh bucket and usable price;
- no source block;
- no active P0/P1;
- `primary_visible_but_brain_uncertain`;
- `runner_visible_but_brain_uncertain`;
- early `core_market_not_confirming_strategy`;
- `too_early_preheat`;
- cheap early NO when market YES is very low, weather path supports, and core
  probability is non-zero.

Soft paper rows are evidence only. They are not "almost strict" and not
Telegram-ready.

## Diagnostic Classes

Duplicate blockers should be grouped into these diagnostic classes so the flow
is readable:

- `timing`;
- `core_market`;
- `price`;
- `source`;
- `brain`;
- `policy`.

## Promotion Rule

Soft paper classes must be evaluated separately.

- 10 closed soft rows: validation only.
- 25 closed soft rows: edge check only.
- 40 closed soft rows: may become `strict_review_only` candidate.

Even after 40 closed rows, promotion target is only `strict_review_only`.
No direct promotion to Telegram, live, or risk changes.

## Current Implementation Pointers

- Paper soft lane and diagnostic classes:
  `scripts/weather_brain_paper_trade_simulator.py`
- Soft support control and 10/25/40 promotion gate:
  `scripts/weather_brain_soft_support_control_board.py`
- Tests:
  `tests/test_weather_brain_paper_trade_simulator.py`
  `tests/test_weather_brain_soft_support_control_board.py`

## Current Status Source Of Truth

Do not treat this policy document as a live status snapshot. Current counts and
candidate state must come from the generated boards:

- `reports/analysis/weather_brain_paper_trade_simulator.json`
- `reports/analysis/weather_brain_supported_closeout_diagnostic_board.json`
- `reports/analysis/weather_brain_soft_support_control_board.json`
- `reports/analysis/weather_brain_strict_paper_signal_board.json`
- `reports/analysis/weather_brain_go_no_go_control_board.json`

Operational interpretation:

- if `strict_paper_signal_candidates` is `0`, Telegram should stay quiet;
- if active effective-flow blockers are only `timing` or
  `historical_local_date`, do not repair price/source/brain blindly;
- if supported closed rows are below 10/25/40, stay in paper/shadow evidence
  collection.

# Checkpoint Batch 02 — Weather-Brain Runtime Candidate (2026-06-15)

This document defines the next honest checkpoint candidate after the staged
docs/governance anchor.

It is intentionally a **candidate**, not yet a committed checkpoint batch. The
runtime files below belong together and should be packaged together.

## Why this candidate exists

The current worktree has a large mixed runtime-quality stream. The fastest way
to turn that into a trustworthy checkpoint is to stop treating it as one giant
blob and instead name the first coherent runtime lane precisely.

This candidate is the first weather-brain runtime cluster with green focused
tests and green smoke coverage during the current checkpoint pass.

## Candidate scope

### Go / No-Go lane

- `scripts/weather_brain_go_no_go_control_board.py`
- `scripts/weather_brain_go_no_go_outputs.py`
- `scripts/weather_brain_go_no_go_reconciliation.py`
- `scripts/weather_brain_go_no_go_helpers.py`

Related tests:

- `tests/test_weather_brain_go_no_go_control_board_post_timing.py`
- `tests/test_weather_brain_go_no_go_control_board_quality_repairs.py`
- `tests/test_weather_brain_go_no_go_control_board_strict_flow.py`
- `tests/test_weather_brain_go_no_go_control_board_watchlist.py`

### Paper simulator lane

- `scripts/weather_brain_paper_trade_simulator.py`
- `scripts/weather_brain_paper_trade_dedupe.py`
- `scripts/weather_brain_paper_trade_outputs.py`
- `scripts/weather_brain_paper_trade_price_context.py`
- `scripts/weather_brain_paper_trade_permissions.py`
- `scripts/weather_brain_paper_trade_summary.py`

Related tests:

- `tests/test_weather_brain_paper_trade_simulator.py`
- `tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py`
- `tests/weather_brain_paper_trade_simulator_fixtures.py`

### Strict signal / timing lane

- `scripts/weather_brain_strict_paper_signal_board.py`
- `scripts/weather_brain_strict_timing_diagnostics.py`
- `scripts/weather_brain_strict_signal_candidate_helpers.py`

Related tests:

- `tests/test_weather_brain_strict_timing_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board.py`
- `tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_bucket_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_diagnostics.py`
- `tests/weather_brain_strict_paper_signal_board_fixtures.py`

### Required JSON-producer companions

These files are not just nearby edits. They are changed producer boards whose
JSON outputs are consumed directly by the lanes above:

- `scripts/weather_brain_pre_flip_alert_board.py`
- `scripts/weather_brain_soft_support_control_board.py`
- `scripts/weather_brain_source_reliability_drilldown_board.py`
- `scripts/weather_brain_telegram_blocker_board.py`

Related tests:

- `tests/test_weather_brain_pre_flip_alert_board.py`
- `tests/test_weather_brain_soft_support_control_board.py`
- `tests/test_weather_brain_source_reliability_drilldown_board.py`
- `tests/test_weather_brain_telegram_blocker_board.py`

## Why these files belong together

- the new helper modules are already imported by active boards and tests;
- the helper modules are not dead code or experiments;
- leaving helper files out while keeping caller changes would create a false
  checkpoint;
- the strict signal helper is imported by the active strict paper signal board,
  so that board belongs to the same packaging boundary;
- the current consumer boards read JSON outputs from changed producer boards:
  `weather_brain_pre_flip_alert_board`,
  `weather_brain_soft_support_control_board`,
  `weather_brain_source_reliability_drilldown_board`, and
  `weather_brain_telegram_blocker_board`;
- this candidate keeps to weather-brain diagnostic/readiness surfaces and does
  not pull in thermal runner or Herbie runtime changes.

## Current evidence

Focused validation already observed during the current checkpoint pass:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_weather_brain_go_no_go_control_board_post_timing.py tests/test_weather_brain_go_no_go_control_board_quality_repairs.py tests/test_weather_brain_go_no_go_control_board_strict_flow.py tests/test_weather_brain_go_no_go_control_board_watchlist.py tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py tests/test_weather_brain_supported_closeout_diagnostic_board.py`
  - result: `152 passed`
- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_weather_brain_strict_paper_telegram_watcher.py`
  - result: `4 passed`
- `bash scripts/money_weather_brain_smoke.sh`
  - result: `230 passed`
- `bash scripts/runner_safety_smoke.sh`
  - result: `38 passed`

Additional current evidence:

- `scripts/weather_brain_go_no_go_control_board.py` imports
  `scripts/weather_brain_go_no_go_helpers.py`
- `scripts/weather_brain_paper_trade_simulator.py` imports
  `scripts/weather_brain_paper_trade_permissions.py`,
  `scripts/weather_brain_paper_trade_summary.py`, and
  `scripts/weather_brain_go_no_go_helpers.py`
- `scripts/weather_brain_strict_paper_signal_board.py` imports
  `scripts/weather_brain_strict_signal_candidate_helpers.py`
- `scripts/weather_brain_go_no_go_control_board.py` reads:
  - `weather_brain_source_reliability_drilldown_board.json`
  - `weather_brain_strict_paper_signal_board.json`
  - `weather_brain_soft_support_control_board.json`
  - `weather_brain_telegram_blocker_board.json`
- `scripts/weather_brain_paper_trade_simulator.py` reads:
  - `weather_brain_pre_flip_alert_board.json`
  - `weather_brain_telegram_blocker_board.json`
  - `weather_brain_source_reliability_drilldown_board.json`
- `scripts/weather_brain_strict_paper_signal_board.py` reads:
  - `weather_brain_pre_flip_alert_board.json`
  - `weather_brain_telegram_blocker_board.json`
  - `weather_brain_source_reliability_drilldown_board.json`
- `docs/script-catalog.md` already catalogs the helper paths as intentional
  board helpers

## Boundary Decision

Boundary decision is now resolved:

- `scripts/weather_brain_soft_support_control_board.py` **must** travel with
  this batch;
- `scripts/weather_brain_pre_flip_alert_board.py` **must** travel with this
  batch;
- `scripts/weather_brain_source_reliability_drilldown_board.py` **must** travel
  with this batch;
- `scripts/weather_brain_telegram_blocker_board.py` **must** travel with this
  batch;
- `scripts/weather_brain_strict_paper_signal_board.py` **must** travel with its
  helper and timing diagnostic files.

These are required for semantic honesty because the consumer boards in this
candidate read their outputs directly.

## Exact Runtime File Set

The exact runtime-side Batch 02 file set is:

- `scripts/weather_brain_go_no_go_control_board.py`
- `scripts/weather_brain_go_no_go_outputs.py`
- `scripts/weather_brain_go_no_go_reconciliation.py`
- `scripts/weather_brain_go_no_go_helpers.py`
- `scripts/weather_brain_paper_trade_simulator.py`
- `scripts/weather_brain_paper_trade_dedupe.py`
- `scripts/weather_brain_paper_trade_outputs.py`
- `scripts/weather_brain_paper_trade_price_context.py`
- `scripts/weather_brain_paper_trade_permissions.py`
- `scripts/weather_brain_paper_trade_summary.py`
- `scripts/weather_brain_pre_flip_alert_board.py`
- `scripts/weather_brain_soft_support_control_board.py`
- `scripts/weather_brain_source_reliability_drilldown_board.py`
- `scripts/weather_brain_strict_paper_signal_board.py`
- `scripts/weather_brain_strict_timing_diagnostics.py`
- `scripts/weather_brain_strict_signal_candidate_helpers.py`
- `scripts/weather_brain_telegram_blocker_board.py`

Matching test-side file set:

- `tests/test_weather_brain_go_no_go_control_board_post_timing.py`
- `tests/test_weather_brain_go_no_go_control_board_quality_repairs.py`
- `tests/test_weather_brain_go_no_go_control_board_strict_flow.py`
- `tests/test_weather_brain_go_no_go_control_board_watchlist.py`
- `tests/test_weather_brain_paper_trade_simulator.py`
- `tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py`
- `tests/weather_brain_paper_trade_simulator_fixtures.py`
- `tests/test_weather_brain_pre_flip_alert_board.py`
- `tests/test_weather_brain_soft_support_control_board.py`
- `tests/test_weather_brain_source_reliability_drilldown_board.py`
- `tests/test_weather_brain_strict_paper_signal_board.py`
- `tests/test_weather_brain_strict_paper_signal_board_bucket_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_diagnostics.py`
- `tests/test_weather_brain_strict_timing_diagnostics.py`
- `tests/test_weather_brain_telegram_blocker_board.py`
- `tests/test_weather_brain_strict_paper_telegram_watcher.py`
- `tests/weather_brain_strict_paper_signal_board_fixtures.py`

## Packaging rule

Do not stage a subset that leaves any of these helper files behind:

- `scripts/weather_brain_go_no_go_helpers.py`
- `scripts/weather_brain_paper_trade_permissions.py`
- `scripts/weather_brain_paper_trade_summary.py`
- `scripts/weather_brain_strict_signal_candidate_helpers.py`

If caller changes travel, their helper modules must travel too.

## Remaining open decision

The remaining question after this boundary pass is narrower:

- whether to stage Batch 02 immediately as the exact runtime file set above, or
- whether to leave still-independent adjacent weather-brain files such as
  `weather_brain_quality_repair_action_board.py` for a later batch.

# Checkpoint Batch 03 — Operational Stabilization and Runtime Quality (2026-06-16)

This document defines the current **checkpoint-ready worktree batch** after the
operational stabilization pass, runtime-tail cleanup, and paper/brain quality
verification.

It is intentionally concrete: this is the exact boundary we can package as a
clean release-point without pretending the next runtime-quality queue is
already solved.

## What this batch is

This batch covers three connected layers:

1. startup/load-pressure and monitoring-warning cleanup;
2. source-runtime tail reporting and repair-board hardening;
3. paper/go-no-go/strict-signal diagnostic quality work that already has green
   focused validation and green smoke coverage.

It does **not** claim that market-specific runtime states like `LTFM`, `OEJN`,
`UUWW`, or `KSEA` are fully repaired in live data. Those remain the next
runtime-quality track after this checkpoint.

## Current checkpoint truth

From the current worktree:

- the startup/runtime stabilization slice is green locally;
- the source-runtime tail slice is green locally;
- the weather-brain go/no-go / paper / strict-signal slice is green locally;
- the worktree still needs packaging discipline, but not blind cleanup.

## Exact file boundary

### Layer A — Operational stabilization / startup pressure

- `polymeteo_unified.py`
- `core/bot_minute_runtime.py`
- `core/minute_runtime_source_health.py`
- `monitoring/project_monitoring.py`
- `trading/project_trade_feed.py`
- `scripts/vps_health_board.py`
- `scripts/thermal_core_live_micro_runner.sh`
- `scripts/money_weather_brain_smoke.sh`

Matching tests:

- `tests/test_unified_heavy_init.py`
- `tests/test_bot_minute_runtime_partial_trade_feed.py`
- `tests/minute_runtime_health_source_policy_base.py`
- `tests/test_minute_runtime_health.py`
- `tests/test_minute_runtime_health_source_policy_followup.py`
- `tests/test_monitoring.py`
- `tests/test_runtime_health.py`
- `tests/test_trade_feed.py`
- `tests/test_vps_health_board.py`
- `tests/test_thermal_core_live_micro_runner_safety.py`
- `tests/test_quality_execution_smoke_boards.py`

### Layer B — Source-runtime tails / evidence-watch quality

- `scripts/source_forward_quality_workbench.py`
- `scripts/source_quality_execution_board.py`
- `scripts/source_runtime_repair_clearance_review.py`
- `scripts/source_runtime_repair_progress.py`
- `scripts/source_runtime_repair_worklist.py`
- `scripts/source_runtime_tail_drilldown.py`
- `scripts/source_tail_evidence_journal.py`
- `scripts/weather_core_watch_evidence_freshness_board.py`
- `scripts/weather_core_watch_evidence_queue.py`

Matching tests:

- `tests/test_source_forward_quality_workbench.py`
- `tests/test_source_runtime_repair_clearance_review.py`
- `tests/test_source_runtime_repair_progress.py`
- `tests/test_source_runtime_repair_worklist_clearance.py`
- `tests/test_source_runtime_repair_worklist_weather_brain.py`
- `tests/test_source_runtime_tail_drilldown.py`
- `tests/test_source_tail_evidence_journal.py`
- `tests/test_weather_core_watch_evidence_freshness_board.py`
- `tests/test_weather_core_watch_evidence_queue.py`
- `tests/test_source_conflict_resolution_board.py`

### Layer C — Weather-brain go/no-go / paper / strict-signal quality

- `scripts/weather_brain_go_no_go_control_board.py`
- `scripts/weather_brain_go_no_go_helpers.py`
- `scripts/weather_brain_go_no_go_quality_state.py`
- `scripts/weather_brain_go_no_go_watch_focus_detail.py`
- `scripts/weather_brain_go_no_go_watch_summary.py`
- `scripts/weather_brain_paper_trade_simulator.py`
- `scripts/weather_brain_paper_trade_summary.py`
- `scripts/weather_brain_quality_repair_action_board.py`
- `scripts/weather_brain_quality_repair_helpers.py`
- `scripts/weather_brain_soft_support_control_board.py`
- `scripts/weather_brain_soft_support_helpers.py`
- `scripts/weather_brain_source_reliability_drilldown_board.py`
- `scripts/weather_brain_source_resolution.py`
- `scripts/weather_brain_strict_paper_signal_board.py`
- `scripts/weather_brain_strict_paper_telegram_watcher.py`
- `scripts/weather_brain_strict_signal_payload.py`
- `scripts/weather_brain_supported_closeout_diagnostic_board.py`

Matching tests:

- `tests/test_weather_brain_go_no_go_control_board_post_timing.py`
- `tests/test_weather_brain_go_no_go_control_board_quality_repairs.py`
- `tests/test_weather_brain_go_no_go_control_board_strict_flow.py`
- `tests/test_weather_brain_go_no_go_control_board_watchlist.py`
- `tests/weather_brain_go_no_go_control_board_cases.py`
- `tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_outcomes.py`
- `tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py`
- `tests/test_weather_brain_quality_repair_action_board_probability_context.py`
- `tests/test_weather_brain_quality_repair_action_board_source.py`
- `tests/test_weather_brain_shadow_hardening_boards.py`
- `tests/test_weather_brain_soft_support_control_board.py`
- `tests/test_weather_brain_source_reliability_drilldown_board.py`
- `tests/test_weather_brain_strict_paper_signal_board_bucket_price.py`
- `tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py`
- `tests/test_weather_brain_strict_paper_telegram_watcher.py`
- `tests/test_weather_brain_supported_closeout_diagnostic_board.py`

### Layer D — Checkpoint governance docs

- `docs/CHECKPOINT_BATCH_02_RUNTIME_CANDIDATE_2026-06-15.md`
- `docs/WORKTREE_CHECKPOINT_PLAN_2026-06-15.md`
- `docs/CHECKPOINT_BATCH_03_OPERATIONAL_STABILIZATION_2026-06-16.md`

## Explicit split-test replacement map

Three older aggregate test files are being replaced by narrower suites in this
batch. That replacement is part of the checkpoint truth, not accidental churn.

Deleted aggregates:

- `tests/test_weather_brain_go_no_go_control_board.py`
- `tests/test_weather_brain_paper_trade_simulator_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_diagnostics.py`

Replacement suites:

- `tests/test_weather_brain_go_no_go_control_board_post_timing.py`
- `tests/test_weather_brain_go_no_go_control_board_quality_repairs.py`
- `tests/test_weather_brain_go_no_go_control_board_strict_flow.py`
- `tests/test_weather_brain_go_no_go_control_board_watchlist.py`
- `tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py`

## Validation snapshot

Focused validation observed on the current worktree:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_source_forward_quality_workbench.py tests/test_source_runtime_repair_progress.py tests/test_source_runtime_repair_clearance_review.py tests/test_source_runtime_repair_worklist_clearance.py tests/test_source_runtime_repair_worklist_weather_brain.py tests/test_source_runtime_tail_drilldown.py tests/test_source_tail_evidence_journal.py`
  - result: `51 passed`
- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_weather_brain_go_no_go_control_board_post_timing.py tests/test_weather_brain_go_no_go_control_board_quality_repairs.py tests/test_weather_brain_go_no_go_control_board_strict_flow.py tests/test_weather_brain_go_no_go_control_board_watchlist.py tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py tests/test_weather_brain_strict_paper_telegram_watcher.py tests/test_weather_brain_supported_closeout_diagnostic_board.py`
  - result: `156 passed`
- `bash scripts/runner_safety_smoke.sh`
  - result: `38 passed`
- `bash scripts/money_weather_brain_smoke.sh`
  - result: `230 passed`
- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_docs_inventory.py tests/test_package_cleanup_review_plan.py tests/test_package_module_inventory.py tests/test_package_module_split_map.py`
  - result: `19 passed`

## What remains outside this checkpoint

The next queue is **runtime-quality follow-up**, not more structural cleanup
inside this batch.

Outside this checkpoint boundary:

- live-data repair for market-specific cases such as `LTFM`, `OEJN`, `UUWW`,
  `KSEA`, and similar active tails;
- VPS redeploy / post-deploy evidence refresh as an operational step, not a
  local worktree classification problem;
- any new paper-signal promotion logic beyond the already-verified diagnostic
  work in this batch.

## Packaging rule

If this batch is staged/committed, it should travel as one checkpoint lane.

Do **not** split it into:

- startup/runtime code without its smoke/test replacements;
- deleted aggregate tests without their new split suites;
- go/no-go / paper / strict-signal board edits without the matching helper and
  diagnostic-test files.

## Plain-language meaning

This worktree is no longer “a bunch of random ongoing edits.”

It is now a coherent batch with:

- a stable operational-stabilization story,
- a stable source-runtime-tail story,
- a verified paper/brain quality story,
- and a documented edge where the next runtime-quality track begins.

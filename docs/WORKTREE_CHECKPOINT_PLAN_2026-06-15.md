# Worktree Checkpoint Plan (2026-06-15)

This document is the safety rail for turning the current dirty worktree into a
clean, trustworthy checkpoint.

It is intentionally practical: the goal is not to explain every historical
change, but to separate what is ready to anchor a release-point from what still
needs review or isolation.

## Plain-Language State

The repo is **not structurally broken**, but the current worktree is too mixed
to be treated as a trustworthy release point yet.

What is true right now:

- structural cleanup of root/runtime contracts is already documented and
  effectively closed;
- the remaining risk is a **large mixed runtime-quality batch** touching
  weather-brain boards, simulator/reconciliation logic, source reliability,
  thermal runner surfaces, and a large matching test expansion;
- before more repair work, we need a packaging pass that separates
  checkpoint-ready work from partial or still-review-needed work.

## Current Measured Shape

- `git diff --stat`: `65 files changed`
- rough churn: `4775 insertions`, `8550 deletions`
- this is still a real batch and should be packaged intentionally, not waved
  through as a casual checkpoint

## Validation Snapshot

Fresh validation run during checkpoint packaging work:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_source_forward_quality_workbench.py tests/test_source_runtime_repair_progress.py tests/test_source_runtime_repair_clearance_review.py tests/test_source_runtime_repair_worklist_clearance.py tests/test_source_runtime_repair_worklist_weather_brain.py tests/test_source_runtime_tail_drilldown.py tests/test_source_tail_evidence_journal.py`
  - result: `51 passed`
- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_weather_brain_go_no_go_control_board_post_timing.py tests/test_weather_brain_go_no_go_control_board_quality_repairs.py tests/test_weather_brain_go_no_go_control_board_strict_flow.py tests/test_weather_brain_go_no_go_control_board_watchlist.py tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py tests/test_weather_brain_strict_paper_telegram_watcher.py tests/test_weather_brain_supported_closeout_diagnostic_board.py`
  - result: `156 passed`
- `bash scripts/runner_safety_smoke.sh`
  - result: `38 passed`
- `bash scripts/money_weather_brain_smoke.sh`
  - result: `230 passed`

Interpretation:

- the checkpoint work is standing on green targeted tests and green smoke
  coverage, not guesswork;
- source-runtime repair boards are green as a batch;
- the weather-brain go/no-go / paper / strict-signal batch is green as a
  batch;
- the remaining work is checkpoint packaging discipline, not evidence of
  current breakage.

## Current Packaging Boundary

The active packaging boundary is now documented explicitly in:

- `docs/CHECKPOINT_BATCH_03_OPERATIONAL_STABILIZATION_2026-06-16.md`

That document is now the authoritative answer to:

- what belongs to the current verified checkpoint;
- which deleted aggregate tests are intentionally replaced by split suites;
- what remains outside the checkpoint as the next runtime-quality queue.

## Change Streams

### Stream A — Structural / governance docs

Files:

- `docs/PROJECT_STRUCTURE_MAP.md`
- `docs/repo-layout.md`
- `docs/script-catalog.md`
- `docs/REPO_STRUCTURE_RELEASE_POINT_2026-06-13.md`

Status: `checkpoint_ready`

Why:

- these continue the already-established repo-governance/structure story;
- they do not change production runtime paths;
- they help explain what is frozen vs what remains operational work.

### Stream B — Weather-brain strict/go-no-go/reconciliation lane

Files:

- `scripts/weather_brain_go_no_go_control_board.py`
- `scripts/weather_brain_go_no_go_outputs.py`
- `scripts/weather_brain_go_no_go_reconciliation.py`
- `scripts/weather_brain_go_no_go_helpers.py`
- `scripts/execution_money_readiness_board.py`
- `scripts/weather_brain_p2_money_repair_worklist.py`
- `scripts/weather_brain_pre_flip_alert_board.py`
- `scripts/weather_brain_telegram_gate_audit.py`
- `scripts/weather_brain_telegram_blocker_board.py`

Related tests:

- `tests/test_weather_brain_go_no_go_control_board_post_timing.py`
- `tests/test_weather_brain_go_no_go_control_board_quality_repairs.py`
- `tests/test_weather_brain_go_no_go_control_board_strict_flow.py`
- `tests/test_weather_brain_go_no_go_control_board_watchlist.py`
- `tests/test_execution_money_readiness_board.py`
- `tests/test_weather_brain_p2_money_repair_worklist.py`
- `tests/test_weather_brain_pre_flip_alert_board.py`
- `tests/test_weather_brain_telegram_gate_audit.py`
- `tests/test_weather_brain_telegram_blocker_board.py`

Status: `needs_review_before_checkpoint`

Why:

- this looks like real product work, not junk;
- blast radius is high because these files affect operator truth about
  readiness, blockers, and money-lane accounting;
- this stream should be validated together, not partially mixed with unrelated
  simulator or thermal changes.
- note: `scripts/weather_brain_go_no_go_helpers.py` is already imported by
  active boards and tests, so it belongs to this stream and must not be left as
  an untracked sidecar.

### Stream C — Paper simulator / closeout / summary lane

Files:

- `scripts/weather_brain_paper_trade_simulator.py`
- `scripts/weather_brain_paper_trade_dedupe.py`
- `scripts/weather_brain_paper_trade_outputs.py`
- `scripts/weather_brain_paper_trade_price_context.py`
- `scripts/weather_brain_paper_trade_permissions.py`
- `scripts/weather_brain_paper_trade_summary.py`
- `scripts/weather_brain_soft_support_control_board.py`

Related tests:

- `tests/test_weather_brain_paper_trade_simulator.py`
- `tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py`
- `tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py`
- `tests/weather_brain_paper_trade_simulator_fixtures.py`
- `tests/test_weather_brain_soft_support_control_board.py`

Status: `needs_review_before_checkpoint`

Why:

- this is one of the biggest active change zones;
- it likely contains useful work we want to keep;
- it must be validated as one lane because simulator rows, closeout counts,
  support counters, and summary output all depend on one another.
- note: `scripts/weather_brain_paper_trade_permissions.py` and
  `scripts/weather_brain_paper_trade_summary.py` are already imported by the
  simulator/tests, so they are part of the canonical stream, not optional
  leftovers.

### Stream D — Strict signal / source / timing diagnostics lane

Files:

- `scripts/weather_brain_strict_paper_signal_board.py`
- `scripts/weather_brain_strict_signal_context.py`
- `scripts/weather_brain_strict_signal_io.py`
- `scripts/weather_brain_strict_signal_outputs.py`
- `scripts/weather_brain_strict_signal_candidate_helpers.py`
- `scripts/weather_brain_strict_timing_diagnostics.py`
- `scripts/weather_brain_strict_price_context.py`
- `scripts/weather_brain_strict_price_operator_detail.py`
- `scripts/weather_brain_strict_repair_classes.py`
- `scripts/weather_brain_pre_flip_bucket_linkage.py`
- `scripts/weather_brain_pre_flip_market_context.py`
- `scripts/weather_brain_hard_source_diagnostic.py`
- `scripts/weather_brain_source_lane_exposure.py`
- `scripts/weather_brain_source_reliability_drilldown_board.py`
- `scripts/weather_brain_source_reliability_outputs.py`
- `scripts/weather_brain_source_reliability_summary.py`
- `scripts/weather_brain_source_resolution.py`
- `scripts/weather_brain_source_split_journal.py`
- `scripts/source_conflict_resolution_board.py`
- `scripts/source_runtime_repair_worklist.py`
- `scripts/weather_brain_strict_flow_repair_worklist.py`

Related tests:

- `tests/test_weather_brain_strict_paper_signal_board.py`
- `tests/test_weather_brain_strict_paper_signal_board_bucket_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py`
- `tests/test_weather_brain_strict_paper_signal_board_source_diagnostics.py`
- `tests/test_weather_brain_strict_timing_diagnostics.py`
- `tests/weather_brain_strict_paper_signal_board_fixtures.py`
- `tests/test_weather_brain_source_reliability_drilldown_board.py`
- `tests/test_source_conflict_resolution_board.py`
- `tests/test_source_runtime_repair_worklist.py`

Status: `needs_review_before_checkpoint`

Why:

- this is the current quality-repair heart of the system;
- it likely contains the most valuable recent work;
- it also has the highest risk of accidental diagnostic drift if committed
  blindly without one consistent validation pass.
- note: `scripts/weather_brain_strict_signal_candidate_helpers.py` is already
  imported by the active strict signal board, so it is part of this lane and
  should be packaged with it.

### Stream E — Quality / audit / supporting boards

Files:

- `scripts/bucket_probability_core_board.py`
- `scripts/core_error_board.py`
- `scripts/heating_path_quality_board.py`
- `scripts/strategy_decision_board.py`
- `scripts/temperature_core_audit_board.py`
- `scripts/weather_brain_quality_repair_action_board.py`
- `scripts/weather_core_pre_signal_evidence_journal.py`
- `scripts/weather_core_watch_evidence_freshness_board.py`
- `scripts/weather_variable_impact_board.py`
- `scripts/vps_health_board.py`

Related tests:

- `tests/test_bucket_probability_core_board.py`
- `tests/test_core_error_board.py`
- `tests/test_heating_path_quality_board.py`
- `tests/test_strategy_decision_board.py`
- `tests/test_temperature_core_audit_board.py`
- `tests/test_weather_brain_quality_repair_action_board.py`
- `tests/test_weather_core_pre_signal_evidence_journal.py`
- `tests/test_weather_core_watch_evidence_freshness_board.py`
- `tests/test_weather_variable_impact_board.py`
- `tests/test_vps_health_board.py`

Status: `likely_checkpoint_ready_after_validation`

Why:

- these look like supportive truth/diagnostic surfaces rather than unsafe live
  execution changes;
- they still need focused validation because they feed operator decisions.

### Stream F — Thermal/live runner lane

Files:

- `scripts/thermal_core_live_micro_runner.sh`
- `scripts/thermal_core_bucket_flip_exit_monitor.py`
- `scripts/thermal_core_upper_no_early_exit_monitor.py`
- `scripts/thermal_core_yes_lp_exit_monitor.py`

Related tests:

- `tests/test_thermal_core_live_micro_runner_safety.py`

Status: `needs_review_before_checkpoint`

Why:

- entry/runner surfaces deserve separate treatment;
- these should not be bundled casually with weather-brain board changes.

### Stream G — Polymeteo 2 / Herbie runtime tooling lane

Files:

- `scripts/polymeteo_2_0_herbie_probe.py`
- `scripts/polymeteo_2_0_herbie_tmax_shadow.py`
- `scripts/polymeteo_2_0_tooling_readiness.py`
- `scripts/run_polymeteo2_conda_herbie.sh`
- `deploy/conda/environment-herbie-runtime.yml`
- `requirements/herbie-runtime.txt`

Related tests:

- `tests/test_polymeteo_2_0_herbie_probe.py`
- `tests/test_polymeteo_2_0_herbie_tmax_shadow.py`
- `tests/test_polymeteo_2_0_tooling_readiness.py`

Status: `separate_checkpoint_or_isolate`

Why:

- this is a coherent tooling/runtime setup stream;
- it does not need to block the main weather-brain checkpoint;
- it should either get its own mini-checkpoint or be held aside explicitly.

## Correct Release-Point Strategy

Do **not** try to create a single mega-commit from the entire current worktree.

Instead:

1. freeze this inventory;
2. package the clearly safe docs/governance stream first;
3. validate and package the main weather-brain runtime-quality lane as one
   intentional checkpoint;
4. keep thermal runner and Herbie runtime streams separate unless they are
   explicitly validated in the same pass.

### Immediate Packaging Debt

The current `script_catalog_inventory` mismatch is specifically:

- `scripts/weather_brain_go_no_go_helpers.py`
- `scripts/weather_brain_paper_trade_permissions.py`
- `scripts/weather_brain_paper_trade_summary.py`
- `scripts/weather_brain_strict_signal_candidate_helpers.py`

These paths already have direct catalog rows, but remain untracked in git.
Because active runtime/test files already import them, they are **not**
experimental leftovers. They must either:

1. be tracked and packaged with their owning streams, or
2. be fully inlined/reverted together with their caller changes.

Leaving them half-introduced would create a false checkpoint.

## Definition of a Good Checkpoint

A checkpoint is good only if:

- worktree meaning is documented;
- every staged file belongs to a named stream;
- focused tests for that stream pass;
- global smoke commands still pass;
- no production entry path was silently renamed;
- we can explain in one paragraph what the checkpoint contains.

## Next Immediate Move

The next correct move is:

1. stage the governance/structure docs stream by itself;
2. inspect the main weather-brain runtime-quality stream for obvious partial or
   contradictory files;
3. run focused tests for the chosen checkpoint batch;
4. only then assemble the release-point commit.

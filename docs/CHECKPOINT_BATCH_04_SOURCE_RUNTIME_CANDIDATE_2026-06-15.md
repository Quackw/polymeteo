# Checkpoint Batch 04 — Source / Runtime Repair Candidate (2026-06-15)

This candidate packages the source/runtime repair support layer that remains
outside the first three staged batches.

It stays separate from:

- the Polymeteo 2 / Herbie runtime setup lane;
- the thermal runner shell lane;
- the money-lane follow-up / action synthesis lane.

## Candidate scope

### Source conflict / worklist chain

- `scripts/source_conflict_resolution_board.py`
- `scripts/source_runtime_repair_worklist.py`

Related tests:

- `tests/test_source_conflict_resolution_board.py`
- `tests/test_source_runtime_repair_worklist.py`

### Weather-brain source support helpers

- `scripts/weather_brain_hard_source_diagnostic.py`
- `scripts/weather_brain_pre_flip_bucket_linkage.py`
- `scripts/weather_brain_pre_flip_market_context.py`
- `scripts/weather_brain_source_lane_exposure.py`
- `scripts/weather_brain_source_reliability_outputs.py`
- `scripts/weather_brain_source_reliability_summary.py`
- `scripts/weather_brain_source_resolution.py`
- `scripts/weather_brain_source_split_journal.py`
- `scripts/weather_brain_strict_flow_repair_worklist.py`
- `scripts/weather_brain_strict_price_context.py`
- `scripts/weather_brain_strict_price_operator_detail.py`
- `scripts/weather_brain_strict_repair_classes.py`
- `scripts/weather_brain_strict_signal_context.py`
- `scripts/weather_brain_strict_signal_io.py`
- `scripts/weather_brain_strict_signal_outputs.py`

Related tests:

- `tests/test_weather_brain_shadow_hardening_boards.py`
- `tests/test_weather_brain_shadow_hardening_boards_followup.py`
- `tests/test_weather_brain_shadow_hardening_boards_post_peak.py`

## Why this candidate is coherent

- these files form the source/runtime repair support layer used by source
  conflict, worklist, strict-flow, and source-reliability surfaces;
- they are closely tied to the already staged weather-brain runtime batch but
  were intentionally left out until their own focused test gate was proven;
- they do not require pulling in Herbie env/runtime setup files;
- they do not require widening into thermal shell/runner changes.

## Validation evidence

Focused validation observed during the current checkpoint pass:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_source_conflict_resolution_board.py tests/test_source_runtime_repair_worklist.py tests/test_weather_brain_shadow_hardening_boards.py tests/test_weather_brain_shadow_hardening_boards_followup.py tests/test_weather_brain_shadow_hardening_boards_post_peak.py`
  - result: `42 passed`

## Exact candidate file set

Runtime-side:

- `scripts/source_conflict_resolution_board.py`
- `scripts/source_runtime_repair_worklist.py`
- `scripts/weather_brain_hard_source_diagnostic.py`
- `scripts/weather_brain_pre_flip_bucket_linkage.py`
- `scripts/weather_brain_pre_flip_market_context.py`
- `scripts/weather_brain_source_lane_exposure.py`
- `scripts/weather_brain_source_reliability_outputs.py`
- `scripts/weather_brain_source_reliability_summary.py`
- `scripts/weather_brain_source_resolution.py`
- `scripts/weather_brain_source_split_journal.py`
- `scripts/weather_brain_strict_flow_repair_worklist.py`
- `scripts/weather_brain_strict_price_context.py`
- `scripts/weather_brain_strict_price_operator_detail.py`
- `scripts/weather_brain_strict_repair_classes.py`
- `scripts/weather_brain_strict_signal_context.py`
- `scripts/weather_brain_strict_signal_io.py`
- `scripts/weather_brain_strict_signal_outputs.py`

Matching tests:

- `tests/test_source_conflict_resolution_board.py`
- `tests/test_source_runtime_repair_worklist.py`
- `tests/test_weather_brain_shadow_hardening_boards.py`
- `tests/test_weather_brain_shadow_hardening_boards_followup.py`
- `tests/test_weather_brain_shadow_hardening_boards_post_peak.py`

## What stays out

Still outside Batch 04:

- `scripts/weather_brain_p2_money_repair_worklist.py`
- `scripts/weather_brain_quality_repair_action_board.py`
- thermal runner lane
- Polymeteo 2 / Herbie runtime lane

## Next move

If this candidate is staged, the remaining dirty state collapses to three clean
future lanes:

1. money-lane follow-up / action synthesis
2. thermal runner lane
3. Polymeteo 2 / Herbie runtime lane

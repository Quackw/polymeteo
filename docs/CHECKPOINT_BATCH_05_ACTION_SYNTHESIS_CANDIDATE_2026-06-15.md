# Checkpoint Batch 05 — Money-Lane Action Synthesis Candidate (2026-06-15)

This candidate packages the follow-up/action synthesis layer that sits on top
of the already staged runtime and quality boards.

It remains separate from:

- the Polymeteo 2 / Herbie runtime setup lane;
- the thermal runner shell lane.

## Candidate scope

Runtime-side:

- `scripts/weather_brain_p2_money_repair_worklist.py`
- `scripts/weather_brain_quality_repair_action_board.py`

Matching tests:

- `tests/test_weather_brain_p2_money_repair_worklist.py`
- `tests/test_weather_brain_quality_repair_action_board.py`

## Why this candidate is coherent

- both scripts are read-only action/report layers, not execution surfaces;
- they synthesize outputs from already staged weather-brain runtime and
  quality/support boards;
- they provide the operator-facing "what next" layer after the underlying
  boards have already been packaged.

## Validation evidence

Focused validation observed during the current checkpoint pass:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_weather_brain_p2_money_repair_worklist.py tests/test_weather_brain_quality_repair_action_board.py`
  - result: `28 passed`

## Boundary notes

- `scripts/weather_brain_quality_repair_action_board.py` reads
  `polymeteo_2_0_tooling_readiness.json`, but the script remains read-only and
  its focused tests pass without needing to package the Herbie runtime lane in
  the same batch.
- this candidate depends conceptually on already staged runtime/quality boards,
  which is exactly why it belongs after Batches 02-04 and not before.

## Next move

If this candidate is staged, the remaining dirty state collapses to just two
major lanes:

1. Polymeteo 2 / Herbie runtime lane
2. thermal runner lane

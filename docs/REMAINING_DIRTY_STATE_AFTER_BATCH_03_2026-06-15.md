# Remaining Dirty State After Batch 03 (2026-06-15)

This note replaces the earlier "after Batch 02" picture with the current
staged reality.

Staged now:

- Batch 01: docs/governance anchor
- Batch 02: weather-brain runtime candidate
- Batch 03: core quality/support candidate

Everything below is still intentionally outside the staged checkpoint.

## Remaining runtime lanes

### Polymeteo 2 / Herbie runtime lane

- `scripts/polymeteo_2_0_herbie_probe.py`
- `scripts/polymeteo_2_0_herbie_tmax_shadow.py`
- `scripts/polymeteo_2_0_tooling_readiness.py`
- `scripts/run_polymeteo2_conda_herbie.sh`
- `deploy/conda/environment-herbie-runtime.yml`
- `requirements/herbie-runtime.txt`

Related remaining tests:

- `tests/test_polymeteo_2_0_herbie_probe.py`
- `tests/test_polymeteo_2_0_herbie_tmax_shadow.py`
- `tests/test_polymeteo_2_0_tooling_readiness.py`

### Source/runtime repair lane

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

Related remaining tests:

- `tests/test_source_conflict_resolution_board.py`
- `tests/test_source_runtime_repair_worklist.py`
- `tests/test_weather_brain_shadow_hardening_boards.py`
- `tests/test_weather_brain_shadow_hardening_boards_followup.py`
- `tests/test_weather_brain_shadow_hardening_boards_post_peak.py`

### Money-lane follow-up / action synthesis lane

- `scripts/weather_brain_p2_money_repair_worklist.py`
- `scripts/weather_brain_quality_repair_action_board.py`

Related remaining tests:

- `tests/test_weather_brain_p2_money_repair_worklist.py`
- `tests/test_weather_brain_quality_repair_action_board.py`

### Thermal runner lane

- `scripts/thermal_core_bucket_flip_exit_monitor.py`
- `scripts/thermal_core_live_micro_runner.sh`
- `scripts/thermal_core_upper_no_early_exit_monitor.py`
- `scripts/thermal_core_yes_lp_exit_monitor.py`

Related remaining tests:

- `tests/test_thermal_core_live_micro_runner_safety.py`

## Meaning

After Batch 03, the remaining dirty state is no longer a broad repo-wide mess.

It is now four explicit future candidates:

1. Polymeteo 2 / Herbie runtime setup
2. source/runtime repair support layer
3. money-lane follow-up / action synthesis layer
4. thermal runner layer

This is a healthy checkpoint shape because:

- the staged checkpoint already contains the structure/governance anchor;
- the main weather-brain runtime lane is staged;
- the core quality/support lane is staged;
- the remaining work is partitioned by purpose instead of mixed together.

## Next correct move

Do not widen the staged checkpoint with random leftovers.

The next clean move is to choose **one** of the remaining four lanes above as
Batch 04, validate it on its own, and only then decide whether it belongs in
the same release checkpoint or the next one.

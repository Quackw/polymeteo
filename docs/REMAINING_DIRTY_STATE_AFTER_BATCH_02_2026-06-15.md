# Remaining Dirty State After Batch 02 (2026-06-15)

This note records what is still outside the currently staged checkpoint
batches.

Staged now:

- Batch 01: docs/governance anchor
- Batch 02: weather-brain runtime candidate

Everything listed below remains intentionally **outside** the staged release
checkpoint for now.

## Remaining modified scripts

### Quality / audit / support boards

- `scripts/bucket_probability_core_board.py`
- `scripts/core_error_board.py`
- `scripts/execution_money_readiness_board.py`
- `scripts/heating_path_quality_board.py`
- `scripts/strategy_decision_board.py`
- `scripts/temperature_core_audit_board.py`
- `scripts/vps_health_board.py`
- `scripts/weather_brain_hard_source_diagnostic.py`
- `scripts/weather_brain_p2_money_repair_worklist.py`
- `scripts/weather_brain_quality_repair_action_board.py`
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
- `scripts/weather_brain_telegram_gate_audit.py`
- `scripts/weather_core_pre_signal_evidence_journal.py`
- `scripts/weather_core_watch_evidence_freshness_board.py`
- `scripts/weather_variable_impact_board.py`

### Thermal runner lane

- `scripts/thermal_core_bucket_flip_exit_monitor.py`
- `scripts/thermal_core_live_micro_runner.sh`
- `scripts/thermal_core_upper_no_early_exit_monitor.py`
- `scripts/thermal_core_yes_lp_exit_monitor.py`

### Polymeteo 2 / Herbie runtime lane

- `scripts/polymeteo_2_0_herbie_probe.py`
- `scripts/polymeteo_2_0_herbie_tmax_shadow.py`
- `scripts/polymeteo_2_0_tooling_readiness.py`
- `scripts/run_polymeteo2_conda_herbie.sh`
- `deploy/conda/environment-herbie-runtime.yml`
- `requirements/herbie-runtime.txt`

### Source/runtime repair lane

- `scripts/source_conflict_resolution_board.py`
- `scripts/source_runtime_repair_worklist.py`
- `scripts/weather_brain_pre_flip_bucket_linkage.py`
- `scripts/weather_brain_pre_flip_market_context.py`

## Remaining modified tests

These remain outside the staged checkpoint because their owning runtime lanes
remain outside it:

- `tests/test_bucket_probability_core_board.py`
- `tests/test_core_error_board.py`
- `tests/test_execution_money_readiness_board.py`
- `tests/test_heating_path_quality_board.py`
- `tests/test_polymeteo_2_0_herbie_probe.py`
- `tests/test_polymeteo_2_0_herbie_tmax_shadow.py`
- `tests/test_polymeteo_2_0_tooling_readiness.py`
- `tests/test_source_conflict_resolution_board.py`
- `tests/test_source_runtime_repair_worklist.py`
- `tests/test_strategy_decision_board.py`
- `tests/test_temperature_core_audit_board.py`
- `tests/test_thermal_core_live_micro_runner_safety.py`
- `tests/test_vps_health_board.py`
- `tests/test_weather_brain_p2_money_repair_worklist.py`
- `tests/test_weather_brain_quality_repair_action_board.py`
- `tests/test_weather_brain_shadow_hardening_boards.py`
- `tests/test_weather_brain_shadow_hardening_boards_followup.py`
- `tests/test_weather_brain_shadow_hardening_boards_post_peak.py`
- `tests/test_weather_brain_telegram_gate_audit.py`
- `tests/test_weather_core_pre_signal_evidence_journal.py`
- `tests/test_weather_core_watch_evidence_freshness_board.py`
- `tests/test_weather_variable_impact_board.py`

## Meaning

This remaining dirty state is not one problem. It is at least four separate
future checkpoint candidates:

1. quality/audit/support boards;
2. thermal runner lane;
3. Polymeteo 2 / Herbie runtime lane;
4. source/runtime repair lane.

That separation is the point. The current release checkpoint is becoming
trustworthy specifically because we are no longer pretending those streams are
one thing.

## Next correct move

Do not widen Batch 02 further.

The next clean move is to pick **one** of the remaining lanes above and create a
Batch 03 candidate for it, with its own tests and smoke evidence.

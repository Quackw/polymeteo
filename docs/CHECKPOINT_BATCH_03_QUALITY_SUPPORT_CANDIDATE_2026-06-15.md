# Checkpoint Batch 03 — Core Quality / Support Candidate (2026-06-15)

This candidate packages the next clean lane after the staged weather-brain
runtime batch.

It focuses on core quality/support boards that feed operator understanding and
runner observability, while staying out of the thermal runner lane and the
Polymeteo 2 / Herbie runtime lane.

## Candidate scope

### Core quality chain

- `scripts/temperature_core_audit_board.py`
- `scripts/heating_path_quality_board.py`
- `scripts/weather_variable_impact_board.py`
- `scripts/bucket_probability_core_board.py`
- `scripts/core_error_board.py`
- `scripts/strategy_decision_board.py`
- `scripts/execution_money_readiness_board.py`

Related tests:

- `tests/test_temperature_core_audit_board.py`
- `tests/test_heating_path_quality_board.py`
- `tests/test_weather_variable_impact_board.py`
- `tests/test_bucket_probability_core_board.py`
- `tests/test_core_error_board.py`
- `tests/test_strategy_decision_board.py`
- `tests/test_execution_money_readiness_board.py`

### Evidence / observability support

- `scripts/weather_core_pre_signal_evidence_journal.py`
- `scripts/weather_core_watch_evidence_freshness_board.py`
- `scripts/weather_brain_telegram_gate_audit.py`
- `scripts/vps_health_board.py`

Related tests:

- `tests/test_weather_core_pre_signal_evidence_journal.py`
- `tests/test_weather_core_watch_evidence_freshness_board.py`
- `tests/test_weather_brain_telegram_gate_audit.py`
- `tests/test_vps_health_board.py`

## Why this candidate is separate

- these files form a real quality/support chain with green focused tests;
- they are operationally important but still read-only/reporting-oriented;
- they should not be mixed with thermal runner shell changes;
- they should not automatically pull in the Herbie runtime setup files.

## Validation evidence

Focused validation observed during the current checkpoint pass:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_bucket_probability_core_board.py tests/test_core_error_board.py tests/test_execution_money_readiness_board.py tests/test_heating_path_quality_board.py tests/test_strategy_decision_board.py tests/test_temperature_core_audit_board.py tests/test_vps_health_board.py tests/test_weather_brain_telegram_gate_audit.py tests/test_weather_core_pre_signal_evidence_journal.py tests/test_weather_core_watch_evidence_freshness_board.py tests/test_weather_variable_impact_board.py`
  - result: `94 passed`

## Boundary notes

- `scripts/vps_health_board.py` reads `polymeteo_2_0_tooling_readiness.json`,
  but the current change still behaves as a read-only observability surface and
  has focused test coverage.
- `scripts/weather_brain_quality_repair_action_board.py` is **not** included in
  this batch yet because it couples core error/probability inputs with source
  drilldown, soft-support, strict-signal, simulator, and tooling-readiness
  surfaces. It deserves its own later batch.
- `scripts/weather_brain_p2_money_repair_worklist.py` is also left out for now;
  it sits closer to money-lane/runtime follow-up than to the pure core-support
  chain above.

## Exact candidate file set

Runtime-side:

- `scripts/bucket_probability_core_board.py`
- `scripts/core_error_board.py`
- `scripts/execution_money_readiness_board.py`
- `scripts/heating_path_quality_board.py`
- `scripts/strategy_decision_board.py`
- `scripts/temperature_core_audit_board.py`
- `scripts/vps_health_board.py`
- `scripts/weather_brain_telegram_gate_audit.py`
- `scripts/weather_core_pre_signal_evidence_journal.py`
- `scripts/weather_core_watch_evidence_freshness_board.py`
- `scripts/weather_variable_impact_board.py`

Matching tests:

- `tests/test_bucket_probability_core_board.py`
- `tests/test_core_error_board.py`
- `tests/test_execution_money_readiness_board.py`
- `tests/test_heating_path_quality_board.py`
- `tests/test_strategy_decision_board.py`
- `tests/test_temperature_core_audit_board.py`
- `tests/test_vps_health_board.py`
- `tests/test_weather_brain_telegram_gate_audit.py`
- `tests/test_weather_core_pre_signal_evidence_journal.py`
- `tests/test_weather_core_watch_evidence_freshness_board.py`
- `tests/test_weather_variable_impact_board.py`

## What stays out

Still outside Batch 03:

- `scripts/weather_brain_quality_repair_action_board.py`
- `scripts/weather_brain_p2_money_repair_worklist.py`
- thermal runner files
- Polymeteo 2 / Herbie runtime files
- source/runtime repair lane files

## Next move

If we continue widening the checkpoint, the next correct move is to stage this
candidate as Batch 03 and then reassess what truly remains outside the release
point.

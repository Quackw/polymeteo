# VPS Thermal Core Copyback Status 2026-06-17

Status: verification checkpoint. No server files were changed. Local code was
not changed; only focused tests were added.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed the VPS protective diff for:

```text
project_thermal_core.py
```

Local architecture note: `project_thermal_core.py` is a compatibility wrapper.
The local implementation lives in:

```text
core/project_thermal_core.py
```

## Verdict

The protective thermal-core server diff is already present locally.

Verified local coverage:

- `core/project_thermal_core.py` already adds settlement-source audit context.
- `core/project_thermal_core.py` already blocks candidates when settlement
  source status is mismatch, missing, or otherwise unclean.
- `core/project_thermal_core.py` already marks settlement mismatch as source
  risk and sets `scanner_live_eligible` to false.
- `core/project_thermal_core.py` already uses fresh `day_state` METAR as a
  thermal trace when feature-log rows are absent.
- `core/project_thermal_core.py` already records `thermal_core_trace_source`.
- `core/project_thermal_core.py` already reads feature-log rows only for wanted
  city/date keys in batch annotation.

Focused tests added in this checkpoint:

- `tests/test_thermal_core.py::test_thermal_core_uses_day_state_metar_when_feature_rows_absent`
- `tests/test_thermal_core_candidate_generator.py::test_generator_blocks_settlement_source_mismatch`

Focused verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_thermal_core.py \
  tests/test_thermal_core_annotation.py \
  tests/test_thermal_core_candidate_generator.py
```

Result:

```text
29 passed
```

## Cleanup Impact

Do not copy `project_thermal_core.py` back from the VPS. It would target the
wrong local file shape because local root `project_thermal_core.py` is only a
compatibility wrapper.

For the cleanup queue, the thermal-core protective copyback item can be treated
as closed. The next smallest protective server diff to review is
`project_auto_trading_bot.py`, specifically live-pool and settlement-source
blockers.

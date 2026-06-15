# Checkpoint Batch 07 — Thermal Runner Candidate (2026-06-15)

This candidate packages the remaining thermal runner shell and exit-monitor
lane.

## Candidate scope

Runtime files:

- `scripts/thermal_core_bucket_flip_exit_monitor.py`
- `scripts/thermal_core_live_micro_runner.sh`
- `scripts/thermal_core_upper_no_early_exit_monitor.py`
- `scripts/thermal_core_yes_lp_exit_monitor.py`

Matching tests:

- `tests/test_thermal_core_live_micro_runner_safety.py`

## Validation evidence

Focused validation observed during the current checkpoint pass:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_thermal_core_live_micro_runner_safety.py`
  - covered inside the combined Herbie/thermal validation run
  - overall result with Herbie/tooling companion: `31 passed`

## Why this candidate is separate

- it changes active shell/operator runtime ordering and guard behavior;
- even with green tests, it deserves its own explicit checkpoint boundary;
- it is the only remaining shell-centric lane after the staged Python/report
  batches.

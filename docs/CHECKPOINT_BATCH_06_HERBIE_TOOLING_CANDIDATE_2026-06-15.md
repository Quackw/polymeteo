# Checkpoint Batch 06 — Herbie / Tooling Candidate (2026-06-15)

This candidate packages the remaining Polymeteo 2 / Herbie tooling lane.

## Candidate scope

Runtime/tooling files:

- `scripts/polymeteo_2_0_herbie_probe.py`
- `scripts/polymeteo_2_0_herbie_tmax_shadow.py`
- `scripts/polymeteo_2_0_tooling_readiness.py`
- `scripts/run_polymeteo2_conda_herbie.sh`
- `deploy/conda/environment-herbie-runtime.yml`
- `requirements/herbie-runtime.txt`

Matching tests:

- `tests/test_polymeteo_2_0_herbie_probe.py`
- `tests/test_polymeteo_2_0_herbie_tmax_shadow.py`
- `tests/test_polymeteo_2_0_tooling_readiness.py`

## Validation evidence

Focused validation observed during the current checkpoint pass:

- `/Users/mac/miniforge3/bin/python3 -m pytest tests/test_polymeteo_2_0_herbie_probe.py tests/test_polymeteo_2_0_herbie_tmax_shadow.py tests/test_polymeteo_2_0_tooling_readiness.py`
  - covered inside the combined Herbie/thermal validation run
  - overall result with thermal safety companion: `31 passed`

## Why this candidate is separate

- it defines environment/tooling readiness and Herbie shadow helpers;
- it should not be mixed with thermal runner shell behavior changes unless
  explicitly desired;
- it has its own runtime contract and test surface.

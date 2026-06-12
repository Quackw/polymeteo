# Monitoring Plan

## Purpose
- Give the repo one small monitoring surface for the canonical live contour and the canonical nightly contour.
- Make runtime/nightly state readable without digging through logs by hand.

## Live metrics
- METAR/source freshness:
  - `metar_pipeline` status / health / mode
  - failed/stale sources and cities
  - cycle freshness and last successful cycle
- Runtime errors:
  - `Traceback` count in recent `logs/runtime.log`
  - `NameError` count in recent `logs/runtime.log`
  - recent error-line pressure
- Preview gate:
  - allow / needs review / blocked counts
  - dominant blocking rules

## Nightly metrics
- Nightly success state:
  - `ok` / `partial` / `failed`
  - module-level pass/fail from the canonical nightly package
- Artifact integrity:
  - present vs missing artifacts
  - failed analysis blocks
- Coverage:
  - covered city count from the nightly decision matrix

## Canonical outputs
- `monitoring/live_status.json`
- `monitoring/live_status.csv`
- `monitoring/nightly_status.json`
- `monitoring/nightly_status.csv`
- `monitoring/summary.md`

## Operational rule
- If live is not fresh but the loop still runs, mark `degraded`, not `dead`.
- If one nightly block fails but the package completes, mark `partial`, not `failed`.
- Monitoring is descriptive and audit-oriented; it does not trigger live actions.

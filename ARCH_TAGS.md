# Architecture Tags

- `live`
  Participates in the canonical production runtime or the user-facing Telegram output path.
- `nightly`
  Participates directly in the canonical nightly package orchestrator.
- `canonical-analysis`
  Analysis/report logic that is actually wired into the canonical nightly contour.
- `legacy`
  Old code paths kept for reference or rollback context. They are not canonical and should not be treated as active product surfaces.
- `parked`
  Potentially useful code that is currently disconnected from live and canonical nightly contours.

## Deployment Rule

If a file is not in the live contour and is not called by `scripts/polymeteo_source_upgrade_package.py`, it is **prepared only**, not deployed.

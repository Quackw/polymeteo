# Server Checkpoint Integration - 2026-05-28

Source checkpoint: `codex/server-autopower-checkpoint-2026-05-28` (`247cc8a`).

This checkpoint is a production-server snapshot, not a product branch to merge wholesale.

## Integrated Into Product Branch

- `scripts/thermal_core_confirmed_lag_learning_audit.py`
- `scripts/thermal_core_confirmed_lag_learning_closeout.py`
- `scripts/thermal_core_upper_no_combined_live_candidate_audit.py`
- `scripts/thermal_core_upper_no_combined_candidate_alert.py`
- `scripts/thermal_core_yes_lp_v2_corridor.py`
- `scripts/thermal_core_yes_lp_v2_quality_audit.py`

These tools are read-only or paper/shadow only. They do not place orders and do not enable live flags.

## Product Adjustments

- `thermal_core_upper_no_combined_candidate_alert.py` now defaults Telegram alerts to disabled.
- Operators can enable those alerts explicitly with `POLYMETEO_UPPER_NO_COMBINED_TG_ALERTS_ENABLED=true`.

## Kept Out Deliberately

- Server backup files such as `*.bak_20260527_*`.
- `scripts/polymarket_weather_topology_watchdog.py.bak_20260528_connection_booster`.
- `com.polymeteo.monitor.plist`.
- Any mass deletions from the server checkpoint.
- Server-only runner differences that disable product test coverage or remove Bucket Flip tooling.

## Reason

The checkpoint captured a working server state, including local deploy history and temporary safety files. The product branch should absorb reusable analysis logic, not inherit server drift.

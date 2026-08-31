# Server68 topology and storage closure V1 — 2026-08-27

Status: `PROVEN`

Boundary: `SERVER68_TOPOLOGY_STORAGE_CLOSURE_V1_20260827T043000Z`

Scope: runtime topology registration for the Moscow NOAA/WRH shadow observer and bounded evidence-journal storage repair. Trading logic, Transition V2, probability, sizing, TP, owners, positions, PnL, live trading, orders, risk, and Telegram were not changed.

## Root causes

1. `weather-noaa-wrh-moscow.timer/service` had been restored after the old upstream HTTP 403 condition disappeared, but the unit was still listed in `runtime_retired_units_manifest.json` and its entrypoint was absent from the canonical/runtime identity manifests. This produced both `retired_unit_reactivated` and `entrypoint_not_in_canonical_manifest`.
2. The closed-journal archiver accepted `*.json*` for `gzip_in_place`. That glob also matched files already ending in `.gz`, so later passes could create `.gz.gz...` chains and waste disk.

## Repair

- Registered the Moscow observer service, timer, and `work/capture_noaa_wrh_timeseries.py` in canonical topology/runtime identity.
- Removed only the obsolete Moscow retired-unit record.
- Made `.gz` terminal for `gzip_in_place` and added a regression test.
- Installed exact hash-matched runtime copies after a narrow backup.
- Ran one natural read-only Moscow observer canary.

Server68 backup:

`/opt/weather-hunt/backups/topology-storage-closure-v1-20260827T043000Z/`

## Verification

- Focused tests: `94 passed`.
- Full suite: `6258 passed, 29 skipped, 180 subtests passed`.
- Runtime topology: `PROVEN`, `121/121` active units proven, `0` unregistered entrypoints, `0` retired reactivations, `0` shared writers.
- Runtime identity: `290/290 PROVEN`.
- Moscow timer: active; canary exit status `0`.
- Server68 `systemctl --failed`: `0`.
- Server68 disk after repair: `69%`, about `24 GB` free.
- Server68 disk dead-man: `PROVEN`, no active incident.
- Paper state before/after: identical SHA256; `49` owners and `49` positions. No historical PnL was rewritten.

## Recoverable storage operation

Sixteen cold archived evidence files were copied and hash-verified on Server174 before local Server68 copies were pruned. The off-host snapshot is:

`/opt/polymeteo_cold_archive/server68/snapshots/20260827T0430Z/`

Server68 retains the source manifest and verification receipt under:

`/opt/weather-hunt/state/server68/archive/offhost_catalog/server174/20260827T0430Z/`

To absorb the off-host snapshot without leaving Server174 above its warning threshold, only SHA256-identical files in the inactive release `20260731T180625Z` were removed after a second hash check. Unique files were retained. Receipt:

`/opt/polymeteo_cold_archive/server68/snapshots/20260827T0430Z/old_release_20260731T180625Z_prune_receipt.json`

Result: `36,114` duplicate files / `7,885,891,184` bytes removed; `983,784,733` unique bytes retained. Active release remained `20260812T1012Z`; executor and both observers stayed active; Server174 disk returned to `74%` with about `21 GB` free; `systemctl --failed` returned `0`.

## Evidence gate

The system is healthy but the trading hypothesis is not yet proven. The frozen evidence gate remains at `1` independent strict station-day out of `30`, with `0` completed strict trades. Continue collecting naturally until `3–5` fully strict completed paper trades and `30` independent station-days. Synoptic, public NOAA/WRH, and AviationWeather remain shadow/read-only during the seven-day comparison window through 2026-09-02.

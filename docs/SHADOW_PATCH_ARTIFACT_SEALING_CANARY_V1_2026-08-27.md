# Shadow patch artifact sealing canary V1 — 2026-08-27

Status: `CANARY_GREEN — MASS_ACTIVATION_DEFERRED`

## Scope and safety boundary

- Server: `Server68` (`68.183.9.4`).
- Only immutable image patches of `world_cloud_shadow` and
  `himawari_cloud_shadow` were examined.
- No model, source priority, reached value, Transition V2 decision, paper
  position, owner, PnL, sizing, TP, live/order/risk or Telegram state changed.
- No source artifact was deleted. Canary sources were moved to a dedicated
  quarantine only after archive and member-hash verification.
- Automatic or fleet-wide sealing is not enabled before the 24-hour canary
  observation boundary.

## Owner and read-path proof

- The producers write immutable timestamp directories under `patches/`.
- Runtime state retains only the last 36 world-cloud or 18 Himawari numeric
  observations and does not retain `patch_path` values.
- Runtime consumers read `latest.json`; repository and systemd search found no
  reader that scans historical patch directories.
- Historical journal rows retain the original patch path as evidence metadata.
  The verified archive manifest is therefore required for restoration.

## Inventory before canary

- `world_cloud_shadow`: 128,797 patch files; 98,083 older than seven days;
  3,775 closed timestamp directories eligible for sealing.
- `himawari_cloud_shadow`: 48,367 patch files; 37,291 older than seven days;
  2,568 closed timestamp directories eligible for sealing.
- Active `state.json`, `latest.json`, `journal.jsonl` and current-day patches
  were explicitly outside the target set.

## Canary result

Boundary: `20260827T1345Z_shadow_patch_canary_v1`.

- World-cloud `20260727T1400Z`: 1 file sealed and quarantined.
- World-cloud `20260727T1410Z`: 34 files sealed and quarantined.
- Himawari `20260727T1240Z`: 5 files sealed and quarantined.
- Total: 40 files, 3 source directories, 3 archives and 3 manifests.
- Every archive member was checked by path, size and SHA256.
- A world-cloud archive was restored into a temporary directory and matched
  its quarantined source byte-for-byte.
- Tool SHA256 was identical locally and on Server68:
  `85a82a92c4de66eac94d29e765799b0083e8f6314db38c00cd2bb233dee01736`.

## Verification

- Focused tests: `3 passed`.
- Full suite: `6292 passed, 29 skipped, 180 subtests passed`.
- `weather-hunt.service`: active, exit status 0, restarts 0.
- Both cloud observers completed their next natural cycles with result
  `success`, exit status 0 and restarts 0.
- `systemctl --failed`: empty.

## What this did and did not save

The canary reduced the active patch-tree inode count by 40, but deliberately
did not free physical bytes: originals remain in quarantine and verified
archives are additional copies. Real disk reclamation is allowed only after a
separate post-boundary health check and removal of the exact quarantine target.
The current canary is intentionally tiny; it proves the mechanism, not a final
capacity saving.

## Next gate

After at least 24 hours, re-check service freshness, failed units, runtime
identity and archive restoration. If all are green, enable only a bounded
sealing batch with a low per-run directory limit. Keep mass deletion and active
day artifacts out of scope.

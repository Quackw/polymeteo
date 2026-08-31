# Server68 consumer generation retention V1 — 2026-08-30

Status: `PROVEN` for the storage repair and both retention units.

Runtime release:
`/opt/weather-hunt/releases/20260830T1220Z_server68_consumer_retention_v1`

Rollback release:
`/opt/weather-hunt/releases/20260830T0940Z_noaa_direct_lossless_queue_v1`

## Root cause

The Server68 pull side retained every immutable Edge Lab and Source Lead
generation.  Server174 already had bounded retention, but the two Server68
consumer caches had no corresponding timer:

- `outputs/edge_lab_remote_v1/staging/generations`: about `8.20 GB`;
- `outputs/source_lead_remote_v1/staging/generations`: about `8.19 GB`.

The full-ladder timer was not storming: it ran once per configured five-minute
tick.  The immediate disk incident was accumulated consumer generations plus
the normal current-day append-only journals.  Root filesystem usage reached
`92.007%` and the Server68 deadman correctly failed closed on storage health.

## Recoverable bounded repair

The existing immutable-generation retention code was reused.  Before apply,
both plans were dry-run and every deletion candidate received a tree SHA256,
file count and byte count.  Apply rehashed each tree immediately before
removal and refused changed or out-of-root targets.

- Edge Lab retained current-good plus the newest `12` generations and removed
  `7,154,810,638` bytes.
- Source Lead retained current-good plus the newest `30` generations and
  removed `8,004,023,651` bytes.
- Total receipt-authorized removal: `15,158,834,289` bytes.
- Root filesystem recovered from `92%` used with about `6.5 GB` free to `74%`
  used with about `21.5 GB` free.

Pre-repair receipts and current metadata are stored under:

`/opt/weather-hunt/backups/server68-consumer-generation-retention-v1-20260830T1215Z`

Only recomputable immutable consumer generations were removed.  The selected
current-good generation was retained by construction.  No authoritative
writer, paper state, PnL state or source receipt ledger was pruned.

## Permanent guard

Two low-priority, bounded Server68 timers were added:

- `weather-edge-lab-generation-retention-v1.timer` keeps `12`;
- `weather-source-lead-generation-retention-observer-v1.timer` keeps `30`.

Both use `Nice=19`, idle I/O scheduling, `CPUQuota=20%`, `MemoryMax=128M`, an
exclusive runtime lock, strict filesystem paths and the current publish
receipt as the ready-generation authority.

Installation canaries completed with `Result=success`.  The Source Lead
canary removed a further `42,178,211` bytes accumulated after the emergency
apply and returned the cache to exactly `30` generations.  New natural Source
Lead generations continued to publish after the canary, proving that pull and
paper observation were not blocked.  The next natural Edge Lab pull also
completed automatically with `Result=success` and atomically published
`edge-lab-0e1703e7ea63fac8025e6442` at `2026-08-30T12:26:02Z`; its generation
directory was present and the prior current-good generation had remained
available throughout the pull.

## Verification

- focused tests: `13 passed`;
- broader runtime/topology/remote tests: `92 passed`;
- full suite: `6523 passed, 29 skipped, 182 subtests passed`;
- staged `systemd-analyze verify`: passed;
- both new topology rows: `PROVEN`;
- all six new runtime identity entries: `PROVEN`;
- Server68 deadman after repair: `Result=success`;
- trading mutations reported by both receipts: `0`.

## Remaining independent health tail

Overall paper-evidence health is not claimed GREEN.  The pre-existing
`20260830T0940Z_noaa_direct_lossless_queue_v1` deployment still has seven
runtime identity hash drifts and one unregistered NOAA Direct entrypoint.
Those mismatches are outside this storage repair and were not hidden by
changing a health boundary.  They are the next narrow identity/topology
repair.

Model, Transition V2/exact-next, filters, sizing, fees, TP, owners, positions,
PnL, live, orders, risk and Telegram were unchanged.

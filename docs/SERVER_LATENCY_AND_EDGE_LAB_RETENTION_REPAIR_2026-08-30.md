# Server latency and Edge Lab retention repair — 2026-08-30

## Verdict

- The retained `transition_causal_latency_sla_breached` was not a current
  exact-book defect. It was produced by evaluating cards from the older
  Server174-dependent intake boundary.
- After the direct Server68 NOAA/AWC intake boundary
  `SERVER68_NOAA_DIRECT_CRITICAL_INTAKE_V1_20260830T093645Z`, the canonical
  canary measured 40 eligible natural cards, 0 above 300 seconds, maximum
  source-first-seen to exact-book latency 211.574 seconds, and 0 delivery gaps.
- Fleet health therefore improved from `BROKEN/RED` to
  `NEEDS_COVERAGE/AMBER`. The remaining reason is 12 missing model-context
  cases, not causal latency.
- Server174 also had an independent storage defect: 66 immutable, recomputable
  Edge Lab generations occupied about 5.3 GiB without retention.

## Changes

1. The latency evidence boundary now begins at the actual direct Server68
   intake activation time. Historical breaches remain preserved and visible;
   the SLA was not weakened.
2. Server174 has a low-priority, single-writer Edge Lab generation-retention
   service and timer. It preserves the ready generation and the eight newest
   generations, verifies every deletion target by tree SHA256, and never
   touches canonical outputs or paper state.
3. Dry-run receipts now persist the explicit `DRY_RUN` terminal status.

## Deployment proof

### Server68

- Active release: `20260830T1415Z_latency_boundary_v1`.
- Rollback/source backup:
  `/opt/weather-hunt/backups/20260830T1415Z_latency_boundary_v1`.
- Canary: boundary id is the direct-intake boundary; 40 measured, 0 over SLA,
  max 211.574 seconds; bridge and canary delivery gaps are both 0.
- Fleet: `AMBER / NEEDS_COVERAGE`; 102 market events, 102 source identities,
  102 supported routes, 0 broken/unsupported/observation-only routes, 12 model
  contexts missing.
- Runtime identity: 516/516 `PROVEN`.
- Topology: 126/126 `PROVEN`, 136 canonical entrypoints matched, shared writers
  0, failed-last-run units 0.
- Paper evidence has no `BROKEN` check. Owners and positions remained 153/153;
  only normal forward receipts/processed-card bookkeeping advanced while the
  runtime continued operating.
- Model, Transition V2, basket selection, sizing, TP, owners, positions and PnL
  code were not changed.

### Server174

- Retention receipt:
  `/opt/polymeteo_executor/runtime/edge_lab_remote_v1/retention_latest.json`.
- Backup and dry-run/apply receipts:
  `/opt/polymeteo_backups/edge-lab-generation-retention-v1-20260830T1415Z`.
- Deleted: 58 verified recomputable generations, 4,956,623,512 bytes.
- Preserved: 8 generations including the exact ready generation.
- Disk improved from 86% used to 80% used; generation storage fell from about
  5.3 GiB to 667 MiB.
- The next natural `14:23Z` compute succeeded and created a new ready generation;
  ready identity exists and generation count became 9 pending the next scheduled
  retention cycle.
- Executor remained active with `NRestarts=0`; failed units are 0.

## Remaining server bottleneck

Server68 still has real CPU scheduling pressure unrelated to the repaired
latency classification. During the proof window load reached 21 and CPU PSI
`some` stayed near 98–99%. The largest active consumer was the Canary1 observer,
which rereads/rebuilds a large accumulated evidence projection; it overlapped
with official closeouts, peak timing, atomic capture and several research/shadow
timers. This does not currently create delivery gaps, but it consumes latency
headroom.

The next safe repair is a separate checkpoint: make the Canary1/fleet evidence
projection incremental (or consume a compact immutable projection), then
stagger only proven background/research timer collisions. Do not change the
critical source/reached/atomic/Transition path merely to lower load average.

## Tests and checkpoint

- Full suite before deployment: `6544 passed, 29 skipped, 182 subtests`.
- Implementation commit: `a0efd736`.
- Live/orders/risk/Telegram changes: none.


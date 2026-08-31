# Transition Edge Incremental Runtime Repair V1 — 2026-08-22

## Outcome

The read-only Transition Edge projection no longer reopens every immutable
atomic gzip bundle on each five-minute pass. Completed bundles are reused from
the append-only edge journal; only a physically missing bundle remains
retryable.

## Root cause

- The worker used about `27 CPU-seconds` per pass.
- Server68 deliberately limits it to `CPUQuota=15%`.
- The work therefore expanded to the exact `TimeoutStartSec=180` boundary and
  was terminated repeatedly.
- Memory was not the cause (roughly `60–71 MiB` peak).

## Repair

- Load each append-only journal once per pass.
- Stop reading the separate post-decision market journal; it was unused and is
  not permitted as fallback for the atomic causal book.
- Do not decompress an already adapted immutable atomic bundle again.
- Continue retrying only `CAUSAL_BOOK_PHYSICALLY_MISSING`.
- Preserve later official outcome attachment without reopening the bundle.

## Proof

- Targeted tests: `27 passed`.
- Final full suite after reconciling both runtime manifests:
  `6025 passed, 29 skipped, 180 subtests`.
- Isolated Server68 `/tmp` replay: `12.08s` wall, `10.90s` CPU, no writes to
  canonical runtime state.
- Installed service canary: `Result=success`, `ExecMainStatus=0`, about `76s`
  wall and `11.40s` CPU, `77 MiB` peak RAM.
- Edge report advanced from `37` to `108` accepted observations after catching
  up the previously timed-out projection.
- Forward acceptance is `2/2` and the canary state now contains five
  independent natural station-days after the boundary. Required canary 1 is
  `KSEA | 2026-08-22` (decision `17:28:52Z`, Edge receipt
  `17:28:59.116127Z`); canary 2 is `KATL | 2026-08-22` (decision
  `17:34:16Z`, Edge receipt `17:34:24.114515Z`). Both have zero canonical
  portfolio, owner, live-order and risk mutations.

## Boundary and rollback

- Boundary: `server68-transition-edge-incremental-v1-20260822T172603Z` at
  `2026-08-22T17:26:03Z`.
- Backup:
  `/opt/weather-hunt/backups/transition-edge-incremental-v1-20260822T172603Z`.
- The backup also contains the pre-reconciliation canonical and identity
  manifests. Installed worker, canonical manifest and identity manifest now
  agree on worker hash
  `7c2989a57641d9604769bd0abcedb6950ca42e6644c962a6da4eb03a419023de`.
- Rollback restores the saved worker, manifest and activation boundary, then
  restarts only the Edge path/timer.

## Safety

The component remains `shadow_only=true`, `decision_influence=false`,
`paper_entry_allowed=false`, `order_path_allowed=false`. Model, probabilities,
bucket selection, sizing, TP, owner, positions, cohort and PnL were not changed.
Live/orders/risk/Telegram remain off.

## Verdict

`PROVEN` for the scoped incremental Edge runtime repair and `2/2` forward
acceptance. This verdict does not activate economic authority and does not
claim profitability.

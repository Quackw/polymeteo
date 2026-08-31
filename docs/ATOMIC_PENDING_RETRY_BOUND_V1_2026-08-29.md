# Atomic Pending Retry Bound V1 — Server68

Date: `2026-08-29`

Boundary: `ATOMIC_PENDING_RETRY_BOUND_V1_20260829T163356Z`

Git implementation commit: `1cd9bbaa` on
`codex/server68-resource-latency-v1`.

## Proven problem

`weather-station-max-jump-atomic-v1.path` intentionally wakes the canonical
atomic worker when the quote cache changes so incomplete exact requests can be
retried. Two incomplete pending requests caused every cache generation to run
both requests with three inner source-sync attempts each. The worker was
therefore active for about `52-56 s` per generation and commonly restarted
within seconds. Example pre-change cycles consumed about `7.7-8.8 CPU-s` and
Server68 CPU PSI `some` remained about `98-99%`.

This was redundant retry work inside the single canonical worker, not a
missing writer and not a Polymarket HTTP latency problem.

## Narrow repair

- Fresh, never-attempted requests retain the existing priority, up to four
  slots, and all three bounded inner source-sync attempts.
- A quote-cache generation processes at most one old pending request.
- An old pending retry makes one capture attempt because the next immutable
  cache replacement is already its retry clock.
- A still-incomplete request is appended to the back of the pending queue, so
  two or more pending requests rotate without loss or starvation.
- Retry age, retry budget, request identity, exact event/token/book validation
  and the sole-writer topology are unchanged.

## Production proof

Backup:
`/opt/weather-hunt/backups/atomic-pending-retry-bound-v1-20260829T163500Z`.

Installed worker SHA256:
`03461f652a0d587d3435c32df7344e5e04ecf13b1abb30e419a73d5bd7551e24`.

Two natural quote-cache generations after the boundary completed as follows:

| Start → finish | Pending processed | Status | CPU |
|---|---:|---|---:|
| `16:33:56 → 16:34:06Z` | 1 | `NO_EVIDENCE=1`, `BROKEN=0` | `2.176 s` |
| `16:34:56 → 16:35:06Z` | 1 | `NO_EVIDENCE=1`, `BROKEN=0` | `2.210 s` |

Both pending requests remained explicit and their order rotated. Wall time fell
to about `9-10 s`, versus `52-56 s` before the repair. No service or supervisor
restart was required.

Post-install checks:

- stabilization freeze: `PROVEN`;
- runtime code identity: `PROVEN`;
- topology: `121 PROVEN`, `2 NO_EVIDENCE`, `0 BROKEN`;
- shared write targets: `0`;
- paper health: `NEEDS_EVIDENCE`, not broken;
- full local suite: `6483 passed, 29 skipped, 182 subtests passed`.

## Acceptance still pending

This proves the retry-load reduction, not the end-to-end latency repair. The
first fleet report after installation still contains only cards whose source
clocks precede this boundary. Fleet cumulative status is `BROKEN`, with
`15/46` post-old-boundary cards over `300 s`, delivery gaps `0`, and
identities/routes `102/102`.

Only new independent natural cards with source-first-seen clocks after this
boundary may be used for latency acceptance. Compare source-to-request,
request-to-worker and request-to-book without resetting historical evidence.

Model formulas, Transition V2, exact-next, filters, sizing, fees, TP, owners,
positions, historical PnL, live, orders, risk and Telegram were not changed.

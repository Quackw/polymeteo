# Server68 owner-blocked lifecycle incremental projection V1

Date: 2026-08-29

## Outcome

The `transition_v2_owner_blocked_shadow_v1` full-journal C-contour is repaired
in production. The runner now consumes only complete appended lifecycle JSONL
rows after a durable byte offset. File device/inode and offset are stored in a
separate atomic projection. Rotation or truncation resets to a safe full scan;
an incomplete EOF row is retained for the next cycle. The projection is
persisted only after shadow state and receipt persistence, so a crash can cause
safe replay but cannot skip unpersisted evidence.

This is lifecycle delivery and infrastructure only. Model, Transition V2,
exact-next, sizing, fees, TP, owner, position, PnL, live, order, risk and
Telegram semantics were not changed.

## Before

The service reread the complete owner-blocked lifecycle journal every five
minutes:

- journal: `205,315,533` bytes / `391,473` rows;
- natural cycle: `557s` wall / `51.170773 CPU-s`;
- memory peak: `128 MB`;
- swap peak: `723 MB`;
- `NRestarts=0`, but the cycle occupied almost the entire timer interval and
  materially contended with the causal path.

The sole fresh latency breach under the preceding boundary was CYYZ at
`363.062499s`: `357.393995s` occurred before request creation and only
`5.668504s` from request to exact book. It overlapped the old heavy
owner-blocked cycle.

## Offline proof

The legacy runner and the projected runner were executed on the same complete
production snapshot. Both scanned `391,473` rows and produced byte-equal shadow
state plus a semantically equal report. The next local no-op scanned `0` rows
and completed in `0.36s`.

Focused freeze/identity/behavior suites passed `31` tests. Final full suite:
`6488 passed, 29 skipped`; failures `0`.

## Production proof

Boundary:
`OWNER_BLOCKED_LIFECYCLE_INCREMENTAL_PROJECTION_V1_20260829T182000Z`.

The one-time production projection build scanned `391,801` rows and completed
in `132s / 12.857673 CPU-s`, with swap `0`. The following scheduled natural
tail-catchup consumed only `660` appended rows:

- wall: `121s` versus `557s` baseline;
- CPU: `12.021240s` versus `51.170773s` baseline, about `76.5%` lower;
- memory peak: `84.7 MB`;
- swap peak: `0` versus `723 MB` baseline;
- new lifecycle receipts: `20`;
- new shadow entries: `1`;
- projection status: `PROVEN`;
- main owner/position/PnL mutations: `0`;
- live order mutations: `0`;
- `NRestarts=0`.

Runtime identity is `495/495 PROVEN`. During deployment the installed unit was
updated before its canonical source copy, causing one transient identity-only
`494/495` health rebuild. The source copy was immediately synchronized; the
next audit returned `495/495 PROVEN`. No service behavior rollback was needed.

Rollback:
`/opt/weather-hunt/backups/owner-blocked-lifecycle-incremental-projection-v1-20260829T1822Z`.

## Forward latency evidence

New evidence-only boundary:
`SERVER68_OWNER_BLOCKED_INCREMENTAL_PROJECTION_V1_20260829T183200Z`.
Historical breaches, including CYYZ, remain preserved. The first rebuilt
report has `0` post-boundary measured cards, `0` delivery gaps and `0` bridge
gaps, so latency is correctly `NEEDS_EVIDENCE`, not proven.

Fresh fleet health is `BROKEN/RED` only because runtime topology remains
`NO_EVIDENCE` during the required 24-hour stability window after historical
kernel OOM events. Runtime identity, source identity and routes are proven:
`495/495`, `102/102`, `102/102`. Do not reset the OOM window.

Server68 deadman is `PROVEN` with `24` consecutive successes, failed units `0`
and disk about `83%`. Server174 executor is active with `NRestarts=0`, deadman
`PROVEN` with `71` consecutive successes, failed units `0`, disk about `80%`.

## Remaining work

Wait for independent natural cards after the new boundary and evaluate
source-to-request, request-to-worker and request-to-book. Do not claim causal
latency acceptance from a zero-card cohort. The repaired owner-blocked reader
still spends CPU applying genuinely new lifecycle events; any further repair
must first prove a separate batch/deep-copy contour without changing protected
economic semantics.


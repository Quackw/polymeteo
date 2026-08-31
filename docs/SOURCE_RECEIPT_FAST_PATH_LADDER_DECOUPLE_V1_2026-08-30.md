# Source Receipt Fast Path / Ladder Decouple V1

Date: `2026-08-30`

Verdict: `PARTIAL — ladder bottleneck removed; strict book/card bottlenecks remain`

## Scope and safety

- Active Server68 release:
  `/opt/weather-hunt/releases/20260830T0804Z_receipt_fast_path_ladder_decouple_v1`.
- Immediate rollback:
  `/opt/weather-hunt/releases/20260830T0757Z_lossless_receipt_queue_v1`.
- The active lossless receipt batch/queue was preserved during integration.
- Server68 remains the only request/card/paper owner. No second writer was
  added.
- Model, ensemble, Transition V2 formulas, basket selection, sizing, TP,
  positions, owners, PnL and activation boundaries were not changed by this
  release.
- Live, orders, risk and Telegram remain disabled.

## Root cause and repair

The event-driven trigger already launched the canonical source bridge without
starting the full Temperature Ladder, but its receipt validator still required
the ladder's retained high water to equal the receipt's previous high water.
That reintroduced the background ladder as an admission gate.

The receipt path now accepts the previous/new high water sealed in the
immutable receipt identity. Ladder output remains an independent control and
semantic-equivalence layer. The legacy executor-state trigger still keeps its
original ladder guard.

The first natural EDDM case also proved that the executor can project a raw
`300750Z` METAR as future `obs_dt=08:00`. The trigger now prefers the canonical
`DDHHMMZ` clock carried by the raw source bulletin and fails closed if no
source clock can be proven.

## Equivalence and tests

- Pre-activation read-only replay: `31 MATCH / 0 MISMATCH`; ten incomplete
  historical receipts stayed fail-closed and were not reconstructed.
- Natural/active fast-path state after activation: `5 comparisons / 5 MATCH /
  0 MISMATCH`.
- Focused integration suite after merging the already-active lossless queue:
  `130 passed`.
- Full suite: `6523 passed, 29 skipped, 182 subtests`.
- Fresh runtime identity: `503/503 PROVEN`.
- Fresh topology: shared writable targets `0`; no canonical hash mismatch.

## Natural post-release canaries

| Station | Transition | Source first seen | Claim | Request | First exact token/book | Strict PROVEN book | Card | Terminal outcome |
|---|---:|---|---|---|---|---|---|---|
| UUWW | 20→21 (target 22) | 08:04:45 | 08:04:54.593 | 08:04:57.284 | 08:05:06.024 | 08:07:59.702 | 08:05:15.029 | explicit `PARTIAL / NO_EVIDENCE`, no economic action |
| FACT | 14→15 (target 16) | 08:05:19 | 08:05:27.587 | 08:05:30.661 | 08:05:49.517 | 08:05:49.517 | 08:08:34.214 | explicit `PARTIAL / NO_EVIDENCE`, no economic action |

The UUWW first exact snapshot was causally captured in `21.024s`, but its first
validation was `NO_EVIDENCE`; the strict `PROVEN` result arrived only after
source/event retries. It must not be represented as a strict 21-second card.

## Latency

For the two new natural events:

| Stage | p50 | p95 | max | Status |
|---|---:|---:|---:|---|
| source first seen → request | 11.97s | 12.25s | 12.28s | target met |
| source first seen → first exact token/book snapshot | 25.77s | 30.04s | 30.52s | target met, but UUWW snapshot initially unvalidated |
| source first seen → strict PROVEN book | 112.61s | 186.49s | 194.70s | target not met |
| successful exact worker start → PROVEN book | 3.14s | 3.27s | 3.29s | healthy |

The intended ladder wait was removed: the old baseline was p50 about `141s`
and p95 about `306s`; the new receipt-to-request path is about `12s` in both
natural cases. The full strict chain is not yet below the requested target
because source/event validation retries and the canary observer remain slow.

## Delivery and economics

- Natural receipts: `2`.
- Requests: `2`.
- Explicit cards: `2`.
- `SILENT_DROP=0`.
- Fleet bridge gaps `0`; canary gaps `0`; fast-path semantic mismatches `0`.
- Both cards ended explicitly `PARTIAL / NO_EVIDENCE`; neither request id is
  present in the natural paper receipt journal. No paper entry was created by
  these canaries and historical PnL was not rewritten.

## Remaining bottleneck (not repaired in this stage)

1. UUWW required repeated source/event validation before the exact book became
   strictly `PROVEN` (`atomic_event_source_incomplete` and temporary exact
   event resolution failures).
2. The canary observer produced the FACT card about 165 seconds after its
   strict book while Server68 CPU pressure was high.
3. Fleet health remains `BROKEN` because its rolling boundary still contains
   six historical cases above 300 seconds and 12 known model-context cold
   starts. Current delivery gaps remain zero.

Per the task boundary, no Stage 2 repair was started.

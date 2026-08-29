# Source Lead active-token dual canary V1 — 2026-08-29

## Verdict

`PARTIAL — SEMANTIC_EQUALITY_PROVEN, CLOCK_DEFECT_FOUND_AND_REPAIRED_IN_GIT`.

The same immutable Source Lead request was computed concurrently on Server68
and Server174.  Canonical Source Lead state, paper state and production timers
were not switched by this canary.

## Fresh control case

- station-day: `ZGGG / Guangzhou / 2026-08-29`;
- leading observation and exact target: `32°C`;
- causal entry book: `1¢ ask / 0.2¢ bid`;
- causal entry total: about `$1.04889`;
- request id:
  `0f92c803063c1759bf8ed94b7baebeab686105a0616684252d9d82447e991392`;
- request archive SHA256:
  `d0256d834580269402503875a708431d6f6606d09db5b69c88944f40d128c874`.

## Dual compute proof

| Host | Wall | User CPU | System CPU | Peak RSS |
|---|---:|---:|---:|---:|
| Server68 | 4.92 s | 3.47 s | 0.77 s | 366,932 KB |
| Server174 | 4.06 s | 3.35 s | 0.78 s | 366,980 KB |

Both results had the same generation, 13 station-days/signals, 12 shadow
paper entries, 11 unresolved cases, two official settlements, zero TP, zero
PnL double counting and zero trading mutations.  The human daily report was
byte-identical.  Machine outputs differed only in per-run timestamps and one
live order-book hash fetched about 0.7 seconds apart.

## Clock defect

Both hosts returned `CURRENT_BOOK_CLOCK_INVALID` for the fresh ZGGG token.
The runner captured its run-level `now` before concurrent network requests,
then compared each later book receive timestamp against that earlier clock.
The book was therefore rejected as if it came from the future.

The Git repair uses each exact-token book's own frozen `captured_at_utc` as the
market checkpoint and lifecycle evaluation clock.  Missing or malformed book
clocks still fail closed; no grace period was added.

Tests after repair: focused `34 passed`; full suite `6449 passed, 29 skipped,
182 subtests`.

## Safety

- model, probabilities and Transition V2 unchanged;
- sizing, fees and TP unchanged;
- canonical paper positions, owners and PnL unchanged;
- live, orders, risk and Telegram unchanged;
- Server174 remains compute-only and has no canonical writer.

Production compute migration remains forbidden until the repaired code is
installed and the same active-token dual canary returns a causal lifecycle
result without `CURRENT_BOOK_CLOCK_INVALID`.

# Source Lead active-token dual canary V1 — 2026-08-29

## Verdict

`PROVEN — ACTIVE_TOKEN_SEMANTIC_EQUALITY_AND_CLOCK_REPAIR`.

Production scheduler migration remains `PARTIAL`: the compute result is still
staging-only and no canonical writer has been switched.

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

## Post-repair dual canary

- request id:
  `b07d8ec079964fa60cf7623d5040eb973910ec92d616388e280f95829af0b5c2`;
- request archive SHA256:
  `68a35717f40312794193f237a46ac4122a5c4ac710d42b1c8d65a5638970ad9b`;
- Server68: `6.07 s`, peak RSS `367,008 KB`;
- Server174: `3.86 s`, peak RSS `367,000 KB`;
- normalized `state.json` and `latest.json`: semantically identical;
- ZGGG: identical honest `CURRENT_BOOK_FULL_BID_DEPTH_INSUFFICIENT` on both
  hosts; the false clock rejection disappeared;
- CYYZ: identical `PROVEN / EXECUTABLE_TP25_REACHED`, shadow-only PnL
  `+$3.95475` on both hosts;
- main PnL influence and all trading mutations: `0`.

The active-token proof gate is closed.  The remaining work is operational:
install request/compute/pull timers using the existing immutable remote-worker
pattern, then disable the local heavy Source Lead timer only after one natural
scheduled generation is verified and published by the sole Server68 writer.

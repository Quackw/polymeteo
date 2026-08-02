# V10 paper repair implementation — 2026-08-02

## Status

Implemented locally as an observation-only parallel layer. It does not alter
v9 selection, live trading, Telegram, risk limits, or order handling.

## Implemented

- A source-aligned weather contract separates:
  - Weather Underground current/daily summary for WU-resolved markets;
  - HKO Regional Weather and HKO Daily Extract for Hong Kong;
  - METAR/VHHH aviation context, retained with `decision_influence=false`.
- Every bucket is labelled `below_bucket`, `inside_bucket`, `passed_above`,
  `source_missing`, or `date_mismatch` with local-date and bucket boundaries.
- The capture state retains a same-city/same-date maximum monotonically while
  preserving a lower source revision as a separate observation.
- Current YES, current NO, +1 YES, and +2 YES are compared from one atomic
  capture generation. Missing or non-executable books remain visible.
- Entry, full/partial exit, and replacement economics use real asks, real bids,
  depth, spread, entry/exit fees, and switch proceeds.
- Intent is explicit: `settlement`, `repricing`, `replacement`, or
  `observation`.
- An atomic v10 board can be started outside the repository and records one
  monetary shadow hypothesis per city/date while retaining every alternative.

## Diagnostic replay of the 23 old official cases

The 23 old cases do not contain the new source contract and are tagged
`pre_repair_diagnostic`. They cannot prove the WU/HKO repair causally.

Results after 5% paper fee:

| Hypothesis | Cases | Hold PnL | PnL without largest winner |
|---|---:|---:|---:|
| frozen v9 selected | 23 | -$16.959021 | n/a |
| current NO where available | 13 | -$3.265808 | -$3.810308 |
| first soft blend (market/model/weather) | 23 | -$21.472271 | -$23.072850 |
| market favourite, exactly one share | 23 | +$1.408340 | +$0.800120 |

The first soft blend failed and is explicitly not promotable. The one-share
hypothesis has 17 wins and 6 losses, total stake $15.516, no hard price cutoff,
and a non-zero position in every scored case. It remains forward-unproven and
must not change v9 until new official evidence is collected.

## Verification completed locally

- Full test suite after final date-alignment repair:
  `4462 passed, 21 skipped, 178 subtests passed`.
- HKO source-contract replay: `5/5` passed for 7, 27, 30, 31 July and 1 August.
- Screenshot control registry: `16` registered records, no validation errors.
- Targeted source/capture/v10/replacement tests pass.
- Python compilation and `git diff --check` pass.

## Server canary completed

- Git candidate: `55b90507` (`codex/time-to-peak-layer`).
- Server 68 ran two isolated generations:
  - `e5c48e27-2c2f-4241-8a05-8f2f1a6e1487`;
  - `ceaddb18-f985-4900-8064-1ae1858af2b5`.
- Restricted canary scope: KLAX (WU), HKO (HKO/VHHH), NZWN (WU),
  110 books per generation, zero fetch errors.
- Every latest row has one shared generation id and a versioned source
  contract. Three current city/dates have all four roles; two future dates are
  preserved as missing/date-mismatched observations.
- High-water state contains only aligned dates. A canary-found defect that
  seeded a future date from today's WU summary was fixed before acceptance.
- The WU Daily Summary cache is an independent producer. Its old copies were
  stale (68: 29 July; 174: 31 July), so an isolated local-date-aware refresh
  was used for the canary. METAR was not substituted for missing WU truth.
- The same 110-row snapshot produced an identical 5-case/3-selection board
  from `/tmp` on server 174.
- Server 68 and 174 reported zero failed systemd units. Server 68 remained in
  collector safe mode with live trading and every Telegram flag disabled.

## Control replay after canary

- 13 cases for 31 July were freshly replayed from 25,044 observations and 253
  real tokens.
- Five cases for 30 July were revalidated from the preserved official replay;
  their raw book file had already been compacted away.
- Market coverage remains 18/18. Official settlement remains 17/18 because
  HKO for 31 July is still open/unconfirmed and is not inferred from the chart.

## Remaining acceptance work

- Install an automatic, local-date-aware WU settlement-cache producer; the
  isolated canary refresh is not yet a durable production schedule.
- Decide whether to connect the v10 board to a timer. It remains isolated and
  does not affect v9.
- Obtain the missing official HKO 31 July settlement if it is published.
- Freeze the candidate version only after the automatic source producer is
  proven fresh.
- Collect at least 20 new officially closed source-aligned cases over at least
  three independent days. Old 23 cases remain diagnostic and do not count.

The repair is not complete until the server cycle and forward cohort are
verified.

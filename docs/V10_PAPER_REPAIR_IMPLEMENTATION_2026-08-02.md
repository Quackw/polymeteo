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

- Full test suite: `4460 passed, 21 skipped, 178 subtests passed`.
- HKO source-contract replay: `5/5` passed for 7, 27, 30, 31 July and 1 August.
- Screenshot control registry: `16` registered records, no validation errors.
- Targeted source/capture/v10/replacement tests pass.
- Python compilation and `git diff --check` pass.

## Remaining acceptance work

- Run a canary capture and v10 board on server 68 for at least two complete
  generations.
- Check hashes, freshness, services, and logs on server 68.
- Prove read-only compatibility on executor 174.
- Re-run the 18 market controls against the deployed capture generation.
- Freeze the candidate version only after the canary evidence is clean.
- Collect at least 20 new officially closed source-aligned cases over at least
  three independent days. Old 23 cases remain diagnostic and do not count.

The repair is not complete until the server cycle and forward cohort are
verified.

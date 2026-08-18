# Fast Causal Heating v1

## Purpose

This is a new forward-only paper/shadow contour.  It repairs the causal time
boundary between direct settlement-station observations, heating state, peak
timing, bucket reachability and executable books.  It does not rewrite Cycle 6
or the active `weather_first_adaptive_bridge_v1` cohort.

## Proven baseline defect

The 2026-08-18 Milan entry combined a fresh station-max jump with a fifth-layer
heating verdict whose source station observation was materially older.  Across
885 same-day fifth-layer rows from 49 stations, median station-source age was
20.43 minutes, p90 was 30.58 minutes, and only two rows met the existing five
minute delivery target.  A recently recomputed peak wrapper therefore did not
prove that its underlying temperature was recent.

## Frozen causal contract

Every assessment records independent clocks for station observation, station
receipt, heating computation and decision.  Later consumers must also record
peak computation and market quote capture.  Freshness is measured from the
station observation, never from the newest wrapper timestamp.

The fast producer is triggered by `wu_fast_current_state.json`, which is
already refreshed by the bounded minute observer.  Repeated wrappers around
the same station observation do not create a new trend.  A new observation
creates a new causal epoch and recomputes heating immediately.

No concrete bucket is authorized from `HEATING_CONTINUES` alone.  The bucket
must expose its Celsius interval and `distance_to_bucket_c`; a timestamped
remaining-gain range from the same epoch must cover that distance.  Price is
not an input to bucket selection.

## Pre-boundary replay

The first magnitude replay used only rows before
`2026-08-18T07:20:10.011336+00:00` and only finalized official station/date
closeouts.  It created no positions and no historical PnL.

- 99 deduplicated temperature stages
- 28 independent station-days
- before climatological p10: 64 stages / 21 station-days, p10 remaining gain
  1.0 C, median 3.333 C
- p10 to median peak: 20 stages / 11 station-days, p10 0.9 C, median 2.0 C
- median to p90 and after p90 remain `NO_EVIDENCE`

The replay also disproved a simpler hypothesis: high observed heating speed by
itself does not prove another degree.  Late-day fast rises often had zero
remaining gain.  Therefore both fresh trajectory and causal peak phase are
required.

## Safety and cohort boundary

- paper/shadow only
- no orders, live flags, risk changes or Telegram
- no automatic model promotion
- old cohorts remain immutable and economically non-additive
- a separate activation boundary is required before any forward receipt
- official settlement, realized paper TP and open mark remain separate

## Acceptance proof

The work is complete only after the new forward consumer proves same-epoch
heating and station jump, selects only a reached or conservatively reachable
adjacent bucket, freezes a two-sided causal book, runs an independent TP and
official lifecycle, passes the complete suite, and completes a backed-up
server68 canary with matching runtime hashes.

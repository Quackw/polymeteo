# NO / Avoid Strategy V2

Module: `forecast/no_avoid_engine_v2.py`

Goal: separate three ideas clearly:

- `NO_candidate_tail`: YES bucket looks overpriced enough that the NO side may be interesting.
- `avoid_yes_v2`: do not buy or strengthen YES, but trust is not high enough to call NO.
- `YES_ladder_hot`: live/observed max already touched a higher bucket while the market has not caught up.
- `YES_value_watch`: model sees possible YES value, still shadow-only.
- `watch_only`: no clear edge.

## Rules

The module compares weather/model probability with market probability after the weather probability already exists.

NO candidate:

- market YES probability exceeds model probability by at least 8pp;
- NO price is practically tradable;
- no weak-trust flags block the trade label.

Avoid YES:

- YES appears overpriced but calibration/source flags are weak;
- or NO payout is not practical.

YES watch:

- model probability exceeds market price by at least 8pp.

YES hot ladder:

- observed/live max has already touched the exact bucket;
- lower buckets breached by observed max are ignored, not promoted;
- if the market is still below the touched-bucket effective probability by at least 8pp, emit `YES_ladder_hot`;
- if the live/proxy path is pressing the adjacent next bucket before the market catches up, emit `YES_next_bucket_breakout` rather than forcing the case into NO/avoid;
- if the YES price is effectively zero/non-tradable, keep it as observation only;
- if the market has already caught up, block tail-NO on that touched bucket and keep it `watch_only`.

This protects Shanghai-type cases where a model can stay too cold while METAR/WU/live max already proves the upper bucket is alive.
Helsinki EFHK May 12 adds the late-day version: a market can look settled at the current bucket, then a northern spring/summer station prints the next whole degree late. If settlement-source alignment is still lagging, the signal stays micro/shadow-only until closeout confirms it.

## Weak Trust Flags

Examples:

- `source_conflict`
- `market_wu_conflict`
- `raw_wu_conflict`
- `bias_gate_block`
- `weak_calibration`
- `herbie_dangerous`

## Status

Shadow-only. This adds evidence to replay and reports, not live decisions.

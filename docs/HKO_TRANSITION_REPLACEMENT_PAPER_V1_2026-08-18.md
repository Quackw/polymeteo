# HKO Transition Replacement Paper v1

## Outcome

Hong Kong now has a separate forward-only paper/shadow lifecycle for replacing
an invalidated exact-next temperature leg.  The existing adaptive-minimum
cohort is intentionally unchanged: its historical positions, PnL, and
activation boundary remain frozen.

## Defect closed

The previous receiver used one economic opportunity id per station-day.  Once
it opened an HKO leg (for example YES 29C), every later exact-next candidate on
that day was rejected as `station_day_opportunity_already_exists`, even after
the official HKO maximum had invalidated that leg.  This protected against
duplicate exposure but also prevented the system from following a genuine
temperature transition.

The new contour separates:

- the station-day economic risk: `HKO|local_date`;
- each immutable paper leg: `HKO|local_date|token_id`;
- the currently selected leg from older invalidated legs.

An old leg is never rewritten or magically closed.  Once its target is proven
invalidated, its selection status becomes `SUPERSEDED_INVALIDATED`; its paper
exposure and eventual official result remain independently auditable.  A new
leg can then be created only for a higher, exact-next HKO bucket.

## Frozen entry contract

A replacement is eligible only when all of these are true:

- station is exactly `HKO` and settlement basis is `hko_official_live`;
- authority, event/token identity, capture generation, and causal book match;
- causal weather verdict is `HEATING_CONTINUES` in an allowed pre/peak phase;
- target is exactly `floor(authorized_max_c) + 1`;
- the previous selected leg was invalidated by a higher authorized maximum;
- the same target token has not already been opened;
- adaptive-minimum execution is fully fillable from the stored ask ladder;
- total paper cost is at most `$5.25` and after-cost expected edge is positive.

The contour is HKO-specific because this repair is justified by HKO's
official live authority path.  It cannot silently generalize the rule to WU,
aviation, or another city.

## Accounting and safety

- Official settlement, realized paper TP, and open mark are separate lines.
- Multiple HKO legs on one date are one independent station-day for promotion
  review; they are not presented as independent wins.
- Cross-strategy PnL is forbidden by the product and economic-dedup contracts.
- Live trading, orders, risk, Telegram, and automatic model promotion remain
  disabled.
- Profitability remains `NO_EVIDENCE` until at least 20 independent official
  HKO station-day closes and official PnL without the largest winner is
  positive.

## Evidence boundary

The HKO 18 August reconstruction is diagnostic evidence for the defect, not a
credited trade.  The new cohort is initialized with a fresh server activation
boundary and does not backfill the visible YES 32C move.  Only receipts created
after that boundary may become evidence for this contour.

## Verification

Fresh local regression after implementation:

- `6013 passed`
- `29 skipped`
- `180 subtests passed`
- `0 failed`

Dedicated tests cover exact-next selection, adaptive-minimum sizing,
invalidation replacement, preservation of the old leg, station-day economic
deduplication, rejection of VHHH/wrong authority/upper-tail candidates,
activation-boundary enforcement, and sealed-state integrity.

Server68 was initialized forward-only at
`2026-08-18T10:49:51.387924+00:00`, baseline generation
`b1e2b9fc-12ef-48b5-b836-d4564e99b558`.  The first canary exited 0 and the
timer is enabled/active.  State contains 0 paper legs, 0 replacement legs, and
0 economic risks, so no historical HKO move was backfilled.  Runtime identity
is `PROVEN 314/314`; `systemd-analyze verify` passed.  Root disk remained 71%
used with about 23 GiB free.

Three pre-existing failed units remain outside this repair:
`weather-fast-causal-heating-forward-v1`, `weather-hunt-healthcheck`, and
`weather-weather-first-adaptive-bridge-v1`.  The HKO service itself completed
successfully and did not create those failures.  Deployment backup:
`/opt/weather-hunt/backups/hko-transition-replacement-20260818T104737Z`.

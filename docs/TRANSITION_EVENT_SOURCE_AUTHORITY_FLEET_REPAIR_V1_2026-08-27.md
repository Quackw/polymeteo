# Transition Event Source Authority Fleet Repair V1 — 2026-08-27

## Outcome

The NOAA station-max delivery contour no longer uses the legacy three-station
constant as its production event universe. Each trigger and bridge decision is
now bound fail-closed to the exact published Polymarket event contract:

`provider + station + local_date + market_unit + event_slug + contract_hash`.

No model probability, value threshold, sizing, fee, TP, owner, position or PnL
semantics changed. Live, orders, risk and Telegram remain disabled.

## Root cause

The settlement-source authority layer had already migrated to dynamic event
contracts, while the pre-ladder trigger and the post-ladder NOAA bridge still
filtered through:

`NOAA_WRH_SETTLEMENT_STATIONS = {UUWW, LLBG, LTFM}`.

Rows outside that set disappeared before request creation. The downstream
delivery health denominator began only at valid atomic bundles, so a row
excluded before intake could not increment `delivery_gaps`.

## Fleet impact proven on Server68

- active 2026-08-27 events: `49`;
- exact `NOAA_WRH` event contracts: `47`;
- stations present in the legacy bridge set: `3`;
- stations excluded by that set: `44`;
- Celsius NOAA markets now eligible through the dynamic bridge: `36` total,
  including the original three;
- Fahrenheit NOAA markets: `11`; they are now explicitly reported as
  `market_unit_not_supported_by_celsius_transition_bridge` and are never
  coerced into a wrong one-degree Celsius request.

The 11 US events use Fahrenheit/range semantics and require a separate exact
market-unit design. They are visible unsupported coverage, not silent loss and
not evidence of a valid one-degree Transition V2 candidate.

## New invariants

1. A declared NOAA event with missing, duplicate or conflicting contract
   identity is visible and fails closed.
2. A proven Celsius NOAA high-water advance creates a transition request for
   any canonical station, not just three legacy stations.
3. The request carries the immutable event authority and contract hash.
4. The atomic worker revalidates that authority before accepting the request.
5. Intake gaps for otherwise valid Celsius source transitions are projected
   into the Transition V2 canary health report.
6. Unsupported Fahrenheit observations are counted separately and cannot
   select a token.

## Regression proof

- dynamic NZWN contract creates a valid NOAA request;
- duplicate/unproven NZWN contract creates no request and remains visible;
- KATL Fahrenheit contract creates no Celsius request and reports the exact
  unsupported-semantics reason;
- RKPK `33→34` and `34→35` create two distinct transition identities;
- replay of the second RKPK source event is deduplicated;
- full suite: `6301 passed, 29 skipped, 180 subtests passed`.

## Forward boundary

- canary boundary:
  `TRANSITION_EVENT_SOURCE_AUTHORITY_FLEET_V1_20260827T120000Z`;
- stabilization freeze:
  `POLYMETEO_STABILIZATION_FREEZE_V1_20260827T120000Z`;
- activation: `2026-08-27T12:00:00Z`;
- pre-boundary cases remain diagnostic only;
- historical PnL is not rewritten.

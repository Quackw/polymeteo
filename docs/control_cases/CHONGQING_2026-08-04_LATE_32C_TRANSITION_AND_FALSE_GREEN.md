# Chongqing / ZUCK — 2026-08-04 late 32°C transition and false-green source state

## Scope

Paper/shadow evidence only. This case does not authorize changes to live,
Telegram, risk, or orders.

## Resolution contract

- Market station: Chongqing Jiangbei International Airport (`ZUCK`).
- Settlement source: Weather Underground daily history for `ZUCK`.
- Market unit: whole degrees Celsius.
- At the time of this note the market economically priced 32°C near 100%, but
  the Gamma event metadata was not formally closed. Treat 32°C as the observed
  running winner until the first following-day WU point and formal settlement
  are stored.

## Confirmed weather trajectory

WU v1 historical observations for 2026-08-04 reported:

- 12:00 local: 28°C;
- 13:00: 30°C;
- 14:00: 30°C;
- 15:00: 32°C;
- 16:00: 30°C;
- 17:00: 32°C;
- 18:00: 30°C.

The day therefore contained a real late degree transition and repeat heating,
not only a resolution-time price jump. The preliminary ZUCK timing passport
has p50 15:42 and p90 17:22, so the 15:00 and 17:00 observations are physically
consistent with Chongqing's late basin-heating window. Cloud cover varied
between BKN and FEW; dew point remained near 22–23°C. No hourly precipitation
amount was present in the checked WU payload.

## Confirmed market trajectory

Public CLOB price history is indicative rather than executable book proof:

- 14:30 local: 31°C about 65.5%, 32°C about 8%;
- 15:00: 31°C about 6%, 32°C about 78.5%;
- 16:00: 32°C about 97%;
- later: 32°C about 99.8%.

This is a strong market-lag candidate, but the exact cheap entry is not yet
PROVEN because the 14:30 bid/ask, depth, spread, source receipt time, and fees
were not stored together in the evidence inspected here.

## What the system saw

- Source-aligned v12 reported `source_missing` for ZUCK repeatedly from about
  12:27 through 15:34 local.
- At about 15:39 it switched to `source_status=complete`, but still treated
  31°C as the current bucket. The synchronous market book already had 31°C
  ask-only at 0.1c and 32°C bid/ask 76/83c. V12 nevertheless selected 31°C YES
  as a shadow monetary choice because the tiny ask dominated expected value.
- Around 16:24 v12 selected 34°C YES as `higher_step_2_yes`.
- Around 16:44 it selected NO 32°C, although 32°C was the observed running
  maximum and ultimately became the market winner. This choice was held behind
  `current_no_timing_conditioning_not_calibrated`.
- All of those selections had `decision_influence=false`; no order or Telegram
  message was sent.
- Airport Degree Transition Shadow v1 first recorded ZUCK around 17:05 local,
  after the profitable transition window. It returned `NO_EVIDENCE` and opened
  no monetary position.

## Defects / repair requirements

1. `source_status=complete` must not be green when the settlement-source high
   water mark conflicts with a decisive synchronous market transition and a
   newer aviation observation. Emit `SOURCE_LAG_CONFLICT` with receipt times.
2. Persist every source publication receipt alongside the same-generation
   current/NO/+1/+2 books at transition cadence; historical midpoint data is
   not executable proof.
3. Degree-transition logic must run before and throughout each airport's p10
   through p90 window, not start after the winning bucket is already near 100%.
4. Selection must not be driven by a 0.1c ask without a bid or causal weather
   support. Cheap price does not select a degree.
5. Once the official running maximum is 32°C, 31°C must have zero probability;
   NO 32°C requires calibrated post-peak evidence and must remain non-monetary
   until proven.
6. Replay the 14:00–17:15 local interval using only source receipt times known
   at each step and exact executable books.

## Classification

`real late heating -> 30°C to 32°C transition -> market repricing -> source coverage gap -> false-green complete status -> wrong shadow degree selections -> missed transition observation`

## Acceptance

- No false `complete` while the causal source receipt needed for the current
  degree is absent or contradictory.
- Exact source receipt and four-book capture exist before, during, and after
  the 31→32 transition.
- Replay distinguishes forecast opportunity, confirmed-fact lag, and late
  settlement.
- Shadow chooses no losing 31°C/34°C/NO 32°C monetary action on the causal
  sequence.
- Official 32°C settlement and resulting paper PnL are stored separately from
  the currently observed near-100% market price.

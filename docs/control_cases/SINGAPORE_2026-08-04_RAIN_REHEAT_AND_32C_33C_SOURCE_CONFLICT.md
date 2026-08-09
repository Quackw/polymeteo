# Singapore / WSSS — 2026-08-04 rain-reheat reversal and 32°C/33°C source conflict

## Scope

Paper/shadow evidence only. No live, Telegram, risk, or order change is
authorized by this case.

## Resolution contract

- Market station: Singapore Changi Airport (`WSSS`).
- Settlement source: Weather Underground daily history for `WSSS`.
- Market unit: whole degrees Celsius.
- The market cannot resolve until the first following-day source point is
  published; revisions before that point count.

At note time the market priced 32°C near 99.8%, but Gamma still showed the
event open. Do not grade 32°C as official yet.

## Confirmed meteorological sequence

WU v1 hourly/half-hourly observations reported:

- 11:00–12:00 local: 31°C, BKN, dew point 25°C;
- 12:30: light rain shower, 30°C;
- 12:41: 29°C with stronger southerly wind;
- 13:00: 26°C, light rain shower;
- 14:00–15:00: recovery to 30°C;
- 15:30–16:30: 31°C;
- 17:00: 32°C;
- 17:30–18:30: 31°C.

This is a real rain-cooled reversal followed by late reheating. It is not only
a settlement-time price jump.

## Confirmed market sequence

Public CLOB history (indicative, not executable book proof by itself):

- 12:15 local: 32°C about 67%;
- 13:15 after rain cooling: 32°C about 7.5%, 31°C about 91.6%;
- 14:30–15:15: 32°C about 5.5–9%;
- 15:45: 32°C about 29%;
- 16:30: 32°C about 6.5%;
- 16:45: 32°C about 18.5%;
- 17:00: 32°C about 81.5%;
- 17:15: 32°C about 99.45%.

The market twice discounted the eventual 32°C hourly maximum after the rain
and after a later cooling wobble. These are strong `REHEAT_REVERSAL_YES`
candidates. Exact executable entry proof still requires the synchronous
bid/ask/depth/fees and source receipt at each candidate time.

## Critical source conflict

- WU v1 hourly history has a maximum of 32°C.
- The WU v3 ICAO daily-summary endpoint reports `temperatureMax=33` for
  2026-08-04 and `wxPhraseLongDay=Showers`.
- The market remains open and prices 32°C near 100%.

Possible explanations include an unlisted between-report maximum, different
precision/rounding, or an upstream summary inconsistency. None is proven yet.
The official result must remain `NO_EVIDENCE` until the following-day point and
formal settlement are captured.

## What the system saw

- Source-aligned v12 reported `source_missing` for WSSS from about 12:27 to
  15:34 local, covering most of the rain collapse and early recovery.
- From about 15:39 it marked the source `complete` and repeatedly selected
  cheap 33°C/34°C alternatives despite no causal proof that those degrees were
  reached.
- Around 17:09 it selected NO 32°C behind the uncalibrated-current-NO gate.
- Airport Degree Transition Shadow v1 began recording WSSS around 17:05, when
  32°C was already bid/ask about 99.0/99.7c; the profitable reheat window had
  largely passed.
- Around 18:20 its current bucket changed from 32°C to 33°C because the WU
  daily-summary running maximum changed to 33°C.
- At 18:55 it observed `CONFIRMED_FACT_LAG_YES` for 33°C at ask 0.2c, no bid,
  20-share shadow allocation. This remained `decision_influence=false`; no
  portfolio position, order, or Telegram message was created.

## Repair requirements

1. Store WU v1 hourly maximum and WU v3 daily-summary maximum as separate
   fields; never silently overwrite one with the other.
2. Emit `SETTLEMENT_SOURCE_CONFLICT` while v1=32 and v3=33, with endpoint,
   receipt time, precision, and rounding semantics.
3. Do not call `source_status=complete` during an unresolved disagreement.
4. Run rain-reheat transition observation continuously through the city p90
   window and preserve the 12:30–17:15 source/book sequence.
5. A cheap 33°C/34°C ask without causal source agreement and without a bid must
   not select the degree.
6. After the following-day point, save the displayed WU daily high, Gamma/UMA
   settlement, and grade both the 32°C reheat candidate and the 33°C
   source-conflict candidate.

## Classification

`rain cooling -> false finish of heating -> late reheating to 32°C -> market lag -> WU v1/v3 32°C/33°C conflict -> unresolved official outcome`

## Acceptance

- No false green while v1, v3, and market disagree on the settlement bucket.
- Source receipts and all four relevant books share one generation at the
  reheat transition.
- Replay distinguishes pre-hit forecast, post-rain reheating, confirmed-fact
  lag, and final settlement.
- The final paper grade is written only after formal settlement.

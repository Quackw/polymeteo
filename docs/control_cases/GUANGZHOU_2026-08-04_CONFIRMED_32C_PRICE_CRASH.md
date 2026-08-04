# Guangzhou / ZGGG — 2026-08-04 confirmed 32°C fact and executable price crash

## Scope and safety

Paper/shadow evidence only. This case does not authorize live, Telegram, risk,
or order changes.

## Resolution contract

- Market and settlement station: Guangzhou Baiyun (`ZGGG`).
- Settlement source: Weather Underground daily history for `ZGGG`.
- Market unit: whole degrees Celsius.
- The displayed and final winning bucket was 32°C.

## Causal weather evidence

The retained same-station aviation sequence showed approximately:

- 08:15 local: current 26°C, dew point 25°C, running maximum 27°C;
- 09:20: 29°C;
- 10:20: 30°C;
- 11:20: running maximum 31°C;
- no later than 13:25: current and running maximum 32°C;
- later cooling to about 28°C did not reduce the recorded daily maximum.

No rain or thunder at the exact crash time is proven by the retained evidence.
Cloud layers varied and humidity was high. The 32°C observation occurred within
the provisional 10:53–15:16 local peak window.

## Executable market evidence

The 32°C YES book rose from about 36/45c around 11:55 local to 89/91c around
13:25 and 92/94c around 13:45. Between about 14:25 and 14:31 the public trade
ledger contains real matched 32°C YES prints at 16c, 12.428c, 10c, 7c and 1c.

Across matched 32°C YES prints at or below 20c in that short interval:

- 11 trades were recorded;
- 240.69 shares changed hands;
- matched notional was about $25.71;
- capturing every fill is not a causal claim about the liquidity available to
  one paper order.

The price recovered to about 89c near 14:42 and 97c near 14:57. This was not a
single chart-rendering point, but exact synchronous depth for every trade is
still incomplete.

## What Polymeteo saw

- Atomic captures retained ZGGG aviation current/running maximum 32°C.
- The source-aligned settlement fields were `source_missing` and the current
  ladder role could not be anchored.
- Frozen v11 retained the observation but did not open a position.
- Source-aligned v12 recorded `selected=false` through the crash window.
- No order or Telegram message was sent.

The missed action is therefore causally linked to the internal source gap. The
external trigger for the market panic remains `NO_EVIDENCE` because raw WU
publication revisions were not archived at each minute.

## Regression requirements

1. Emit `SOURCE_MISSING_WITH_AVIATION_CONTEXT` when same-station aviation data
   survives an absent settlement-source snapshot.
2. Preserve the aviation maximum and all market observations without granting
   monetary permission from aviation context alone.
3. Health must be `NO_EVIDENCE`, never green, during this state.
4. Archive raw WU receipts and synchronous current/NO/+1/+2 books throughout
   a confirmed-fact price crash.
5. Replay the 13:20–15:05 interval using only evidence available at each step.
6. Compare hold, fast exit, partial exit and settlement without assuming all
   historical matched volume was available to one order.

## Classification

`same-station 32°C fact -> temporary executable market collapse -> internal source_missing -> missed confirmed-fact lag observation`

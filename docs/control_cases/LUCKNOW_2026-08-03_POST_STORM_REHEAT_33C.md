# Lucknow / VILK, 3 August 2026 — post-storm reheating to 33°C

Status: permanent causal replay case. The official final settlement value was
not yet present at capture time; 33°C is the operational running maximum and
market leader, not a prematurely asserted final result.

## Causal weather timeline (local time, UTC+5:30)

- 05:30–06:30: 25–26°C, thunderstorm/rain, saturated air, low visibility and
  extensive cloud. This was a real cold interruption, not a market artefact.
- 07:30–11:30: 27–28°C, light rain/drizzle, haze/mist and OVC/BKN cloud.
- 12:00: 30°C; rain had eased and cloud breaks allowed renewed heating.
- 12:30–13:00: 31°C.
- 13:30–14:00: 32°C.
- 14:30–15:00: 33°C with dew point 27–28°C, haze, weak wind and broken cloud.
- 15:30: temporary dip to 32°C; 16:00: return to 33°C. No 34°C observation was
  present in the contemporaneous VILK METAR sequence.

The preliminary city peak window is 13:11–15:35 local, with a median near
14:23. The 12:00–12:30 recovery therefore still had material heating time.

## Executable market evidence

- 12:00: 33°C YES 0.09/0.14, ask depth about $1,440, spread 0.05.
- 12:25: old 31°C YES had an executable bid of 0.42; 33°C YES ask was 0.11.
- 12:30: old 31°C YES 0.42 bid with about $33 bid depth; 33°C YES 0.05/0.08
  with about $1,250 ask depth and 0.03 spread.
- 13:00: 33°C YES 0.10/0.15; 34°C YES 0.04/0.07.
- 14:00: 33°C YES 0.44/0.64; the wide spread made late entry materially worse.
- 14:30: 33°C YES 0.81/0.87 after VILK physically reached 33°C.
- 15:00: 33°C YES 0.65/0.70 and 34°C YES 0.28/0.34. The subsequent 34°C
  spike was a genuine late speculative repricing, but it was not accompanied
  by a VILK observation of 34°C.

## What Polymeteo saw

- The atomic book collector preserved 1,572 VILK book rows and the relevant
  depth, spread and timestamps.
- The weather passport stayed `row_missing` from 05:30 until 15:50 local:
  current temperature, running maximum and aviation context were all null.
- At 15:50 a current-day summary finally supplied running max 33°C, too late
  for the causal 12:00–14:30 decision window.
- The v10 shadow record retained 22 observations but marked current YES,
  current NO, +1 YES and +2 YES as missing because no weather degree anchored
  the role mapping. It opened no v10 monetary position and sent no Telegram.
- A separate legacy Telegram paper position had bought 31°C YES at 0.16 on
  2 August 07:45 local. It remained `open_unpriced`; it was neither closed at
  the 0.42 executable bid nor replaced by 33°C at the 0.08 ask.

## Required replay assertions

1. Fresh VILK METAR context must be present even when the WU row is absent.
2. Missing WU current/final data must remain an observation, not stop book
   preservation or role construction.
3. At 12:30, the replay must compare hold 31°C with selling at the real 0.42
   bid and buying 33°C at the real 0.08 ask, including depth, spread, fees and
   partial fill limits.
4. The post-storm sequence must be recognised as renewed heating, while the
   15:30 one-degree dip must not erase the already reached daily maximum.
5. The 34°C late spike must remain a separate observation and must not replace
   33°C without physical/weather evidence and executable switching economics.
6. Official settlement must be stored separately from the operational running
   maximum; historical snapshots must not be rewritten.
7. Live, Telegram, risk and orders remain unchanged.

## Classification

`real post-storm reheating → executable 33°C opportunity → stale/missing VILK passport → legacy wrong-degree position not replaced → operational maximum 33°C; official final pending`

## Causal replacement replay — completed 3 August

The raw books confirm the two legs belonged to the same atomic generation
`9f66e884-34e5-4470-94bc-f40254f8f2ce` at 12:30 local.

- Old 31°C YES: bid/ask 0.42/0.43; the top bid alone contained 9.84 shares,
  enough to sell the full 5.95238095-share $1 paper position opened at 0.16.
- Exit: gross $2.50, 5% paper exit fee $0.125, net $2.375.
- New 33°C YES: bid/ask 0.05/0.08. Walking the real ask ladder bought
  24.51936508 shares at average 0.09224973; it did not pretend all liquidity
  was available at the displayed 0.08.
- Total new cost was exactly the $2.375 exit proceeds, including the new-entry
  fee. No extra stake was added and there remained one monetary position.
- If the official result is eventually 33°C, this path pays $24.51936508 and
  produces +$23.51936508 relative to the original $1. This remains a scenario,
  not booked PnL, until official settlement is attached.

This proves the replacement was technically executable. It does not prove
that the frozen model knew with sufficient causal probability to choose 33°C;
that probability was missing because the VILK passport was broken at the time.

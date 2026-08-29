# Hong Kong / HKO — 2026-08-26 early 29.9°C and post-peak NO30 gap

## Verdict

- The source contract was correct: HKO Regional Weather supplied the live
  current/running maximum and HKO Daily Extract is the official final source.
- HKO reached a provisional running maximum of 29.9°C very early in the local
  day. Polymeteo had a complete HKO plus exact-book bundle no later than 01:01
  Hong Kong time.
- The market did not immediately treat 29°C as final. Immediately before the
  decisive repricing at 15:50 local, 29 YES was 0.13/0.15 and 30 YES was
  0.58/0.60. At 15:57 the books started rotating abruptly; by 15:59, 29 YES
  was 0.94/0.99 and 30 YES was 0.01/0.02.
- Transition V2 did not buy 30 YES. This was correct: its exact-bucket
  probability was about 27.6% against a 60% ask.
- A distinct post-peak hypothesis existed: 30 NO was executable at 0.42 just
  before the move. No paper position was created. The HKO post-peak observation
  could not satisfy the existing same-station cooling proof because VHHH is
  correctly context-only and the dedicated HKO current/max contract is not
  currently accepted by that guard.
- The screenshot and market price strongly indicate 29°C, but the HKO Daily
  Extract final had not yet been published at review time. Therefore realized
  paper PnL and official settlement PnL are both absent.

Classification: **real executable shadow opportunity, no actual entry, HKO
post-peak evidence-adapter gap; official outcome pending**.

## Screenshot evidence

- Full ladder screenshot:
  `f650a466eb1c3080e33be6cc89c4d447be3173dcac8c5b63b916b3855612bfa2`.
- 30°C chart screenshot:
  `b3c07764952277af851db91d6ebd515aed319f375ad5e68c62db4e4828f054bb`.
- Visible result at capture: 29°C 99.9%; 30°C below 1%.
- Visible 30°C market volume: $36,972.
- The screenshots contain no exact cursor time and are not execution evidence.

## Source contract

- Market/live station: HKO.
- Live source: Hong Kong Observatory Regional Weather.
- Official final: HKO Daily Extract / Absolute Daily Max, monthly report
  fallback.
- Bucket rule: `one_decimal_floor`; 29.9°C belongs to the 29°C bucket.
- VHHH/NOAA Aviation Weather: nearby aviation context only,
  `decision_influence=false`; it cannot set the HKO maximum.
- Source-authority audit for `HKO|2026-08-26`: GREEN.
- At 21:20 local the live HKO record still said `final_published=false`,
  provisional maximum 29.9°C.

The new Synoptic international entitlement is irrelevant to this event: this
market uses HKO, not a NOAA/WRH station.

## Causal timeline (Hong Kong local time, UTC+8)

| Local time | HKO current / max | Model P(29) / P(30) | 29 YES bid/ask | 30 YES bid/ask |
|---|---:|---:|---:|---:|
| 01:01 | 29.7 / 29.9 | about 3.0% / 34.5% | 0.05 / 0.06 | 0.45 / 0.47 |
| 03:36 | 29.5 / 29.9 | 3.0% / 34.5% | 0.11 / 0.12 | 0.48 / 0.49 |
| 06:01 | 29.3 / 29.9 | 3.0% / 34.5% | 0.13 / 0.14 | 0.45 / 0.46 |
| 09:01 | 27.5 / 29.9 | 3.0% / 34.5% | 0.28 / 0.32 | 0.43 / 0.45 |
| 12:01 | 29.0 / 29.9 | 2.1% / 27.6% | 0.12 / 0.13 | 0.57 / 0.60 |
| 15:50 | 28.6 / 29.9 | 2.1% / 27.6% | 0.13 / 0.15 | 0.58 / 0.60 |
| 15:57 | 28.6 / 29.9 | unchanged | 0.90 / 0.95 | 0.04 / 0.55 |
| 15:59 | 28.6 / 29.9 | unchanged | 0.94 / 0.99 | 0.01 / 0.02 |
| 16:02 | 28.7 / 29.9 | unchanged | 0.97 / 0.99 | no bid / 0.01 |

The collector did not preserve a valid HKO source row at exactly midnight, so
the provider's exact first 29.9 publication time is not proven. What is proven
is that the full HKO/source/book bundle contained 29.9 by 01:01 local.

## What the model did

At 15:50 local:

- official HKO current/max: 28.6/29.9°C;
- calibrated terminal mean: 31.314°C;
- calibrated standard deviation: 1.473°C;
- exact probability P(29): 2.12%;
- exact probability P(30): 27.59%;
- 30 YES ask: 0.60.

Therefore the ordinary exact-next YES trade had negative model value and the
absence of a Transition V2 entry was correct. This case must not be described
as a missed YES30 trade.

The atomic passport also retained VHHH context: past-peak phase, TSRA/SHRA,
and only 0.2°C remaining gain. That context was correctly non-authoritative.
It can support a shadow hypothesis but must not replace HKO observations.

## Exact executable alternatives before the repricing

At 15:50 local, in one immutable generation:

### 29 YES

- bid/ask: 0.13/0.15;
- first ask: 8 shares;
- order minimum: 5 shares;
- a $1 entry filled 6.66666667 shares at 0.15;
- book hash: `fcfc7801dde627ef5e03c6f5239361b0f52bfc4c`;
- token: `17692007850927708197428611795896882914036880522824225257741798632187882567522`.

This was executable, but it was not positive according to the terminal model
(2.12% versus 15%) and it is not part of exact-next Transition V2.

### 30 NO

- bid/ask: 0.40/0.42;
- first ask: 8 shares;
- order minimum: 5 shares;
- the $1 capital floor alone would require 2.38095238 shares, so the exchange
  minimum controls: 5 shares at a gross cost of $2.10;
- book hash: `60dd83bc6695d36f7516c276d4f11ed2373b0039`;
- token: `39146061622034862483006793822640893702829033278782558350673557218701465825380`.

If the official outcome later confirms 29°C, the gross hypothetical settlement
profit of that five-share NO30 would be $2.90 before fees. This is shadow
economics only; no entry occurred and no historical PnL is created.

### 30 YES avoided

- bid/ask: 0.58/0.60;
- order minimum: 5 shares, hence minimum gross position $3.00;
- exact P(30): 27.59%, below the ask;
- no Transition V2 position was created.

## Why no paper entry existed

- `station_max_jump_atomic_v1`: no HKO jump receipt for this date. The 29.9°C
  maximum was already present near the start of the day, not a new late reached
  transition.
- `transition_v2_shadow_observer_v1`: no HKO transition card.
- `transition_v2_natural_paper_bridge_v1`: no HKO lifecycle receipt.
- `operator_paper_portfolio_v1`: no HKO position.
- `hko_transition_replacement_paper_v1`: zero opportunities and zero legs.
- `airport_degree_transition_shadow_v1`: retained the books but selected no
  monetary paper action.

The post-peak lane specifically rejected HKO because:

- `post_peak_cooling_not_confirmed`;
- the proof adapter searched for a same-station aviation observation;
- VHHH is not HKO and was correctly `context_only`;
- the dedicated HKO current/max pair was available but was not used by this
  cooling-proof adapter.

This is narrower than a model failure. The terminal distribution remained
upper-tailed, while the separate post-peak strategy could not establish its
own HKO-specific eligibility proof.

## Contrast with the 3 August HKO control case

The 3 August case showed a real late reheating: HKO appeared to stall at 27.9°C
and later reached 28.4°C. It proves that a falling current temperature alone is
not enough to buy upper-bucket NO.

The 26 August case is the opposite outcome: 29.9°C appeared near the start of
the day, remained the maximum, and the market finally rotated to 29°C late in
the afternoon. Together the two cases require a calibrated forward test of
HKO post-peak finality. They do not justify a production shortcut such as
`current < max -> buy NO`.

## Repair decision

Do not change Transition V2, its probability formula, exact-next selection,
TP, sizing, or owner rules from this single case.

The bounded next action is a forward-only HKO adapter for the already separate
`POST_PEAK_UPPER_NO` shadow:

1. use HKO Regional Weather current and running maximum as the same-source
   physical pair;
2. retain VHHH only as optional, non-authoritative context;
3. require a calibrated HKO stall/cooling window and explicit late-cross risk;
4. capture the immutable exact `X+1 NO` book when eligibility first becomes
   true;
5. keep it shadow/paper-only until independent HKO station-days include both
   late-reheat and no-reheat outcomes;
6. never backfill this 26 August case as an actual position.

## Accounting

- actual paper entry: none;
- realized paper TP: none;
- open mark: none;
- official settlement: pending HKO Daily Extract;
- hypothetical executable edge: 30 NO at 0.42, five-share minimum, shadow only;
- live/orders/risk/Telegram mutations: zero.

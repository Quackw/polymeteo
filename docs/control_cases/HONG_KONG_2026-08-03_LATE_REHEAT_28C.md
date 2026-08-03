# Hong Kong / HKO — 2026-08-03 late reheating into 28°C

## Status

- Screenshot observed at approximately 17:19 Hong Kong time.
- Market leader at screenshot time: 28°C, approximately 99.8%.
- HKO Daily Extract final: not published at the time of the review.
- Classification remains provisional until `Absolute Daily Max` is available.

## Source contract

- Market, physical-pass and settlement station: HKO.
- Operational temperature and running maximum: HKO Regional Weather.
- Official final: HKO Daily Extract `Absolute Daily Max`.
- Aviation context only: VHHH; `decision_influence=false`.
- Bucket rule: `one_decimal_floor`.

## Causal weather sequence (Hong Kong local time)

- 08:00: HKO current 25.2°C, running maximum 25.7°C. VHHH 26/25°C,
  scattered cloud, light showers, east wind 5 kt.
- 11:55: HKO reached 27.0°C.
- 13:10: HKO current/running maximum 27.9°C. VHHH 29/24°C,
  scattered cloud, light showers, east-northeast wind 9 kt.
- 14:30–15:00: HKO current fell to 27.6–27.5°C while its running maximum
  stayed 27.9°C. This created a plausible temporary 27°C outcome.
- 15:40: HKO late reheating reached current 28.2°C and running maximum
  28.4°C. This physically entered the 28°C bucket.
- 18:10: HKO current fell to 27.1°C while the running maximum remained
  28.4°C. VHHH was 29/24°C, FEW/SCT, no phenomenon, east-southeast wind
  11 kt. The official last-hour rainfall was 0.0 mm.

The HKO maximum was monotonic. The later fall in current temperature did not
erase the 28.4°C running maximum.

## Executable market sequence

| Local time | HKO current / max | 27 YES bid/ask | 27 NO bid/ask | 28 YES bid/ask | 29 YES bid/ask |
|---|---:|---:|---:|---:|---:|
| 08:00 | 25.2 / 25.7 | 0.27 / 0.28 | 0.72 / 0.73 | 0.13 / 0.16 | 0.08 / 0.09 |
| 12:00 | 27.0 / 27.0 | 0.25 / 0.36 | 0.64 / 0.75 | 0.51 / 0.52 | 0.16 / 0.19 |
| 14:00 | 27.7 / 27.9 | 0.04 / 0.06 | 0.94 / 0.96 | 0.70 / 0.72 | 0.23 / 0.24 |
| 15:00 | 27.5 / 27.9 | 0.71 / 0.74 | 0.26 / 0.29 | 0.17 / 0.20 | 0.03 / 0.06 |
| 16:00 | 28.0 / 28.4 | no bid / 0.001 | 0.999 / no ask | 0.96 / 0.98 | 0.02 / 0.03 |
| 17:00 | 27.7 / 28.4 | no bid / 0.001 | 0.999 / no ask | 0.995 / 0.996 | 0.001 / 0.005 |

At 15:00, before the HKO 28°C confirmation, executable alternatives existed:

- 28°C YES: ask 0.20, bid 0.17, spread 0.03, ask depth about $6,180;
- 27°C NO: ask 0.29, bid 0.26, spread 0.03, ask depth about $951.

The 27°C NO alternative covered any final bucket other than 27°C and was the
more general expression of a possible late pass. It was still probabilistic at
15:00 because HKO had only reached 27.9°C. After the 15:40 HKO confirmation,
28°C repriced rapidly and was already 0.96 / 0.98 at 16:00.

## System behavior

- The atomic ladder collector preserved HKO and the relevant books.
- A pre-quarantine v10 monetary paper position already existed in 25°C YES.
- It was opened at 00:22 local time at an average entry near 0.00777461 for a
  $1 paper stake, selected from an unfitted probability/expected-PnL score.
- The position remained active and was not replaced as HKO advanced through
  26°C, 27°C and 28°C.
- After the v10 quarantine, new generations were observation-only; no new
  monetary position was opened from this move.
- `orders_sent=false`, `telegram_sent=false`, live and risk unchanged.

## Classification

- real late/repeated heating: yes;
- late market settlement: no evidence;
- isolated price jump: no, multiple executable books and depth were present;
- wrong initial degree / unnecessary pre-quarantine entry: 25°C YES;
- profitable missed replacement: no evidence. The archive contains only one
  five-minute generation after HKO first passed 25°C in which 25°C YES still
  had a bid, and that bid was only 0.001;
- missed executable opportunity: 28°C YES or 27°C NO before confirmation,
  but only probabilistic until HKO reached 28.0°C;
- early exit: no; the failure was failure to replace/exit;
- station error: no evidence;
- Telegram delay: no;
- official outcome: pending HKO Daily Extract.

## Permanent lesson

Keep this case in the permanent control set for all of the following:

1. HKO `one_decimal_floor` bucket transition from 27.9°C to 28.0+°C.
2. Current temperature falling while the running maximum remains monotonic.
3. Late/repeated heating after an apparent afternoon stall.
4. Separation of HKO decision evidence from warmer VHHH aviation context.
5. Real-book replacement accounting for an already open wrong-degree paper
   position, including the old bid, new ask, depth, spread, fees and switch
   cost.
6. Observation-only quarantine must retain all alternatives without creating
   a new monetary position.

## Causal replacement replay — completed 3 August

The raw archive was replayed by `capture_generation_id`, not from the chart.
There were 158 HKO generations for the local date.

- At 10:20 local HKO first printed 26.0°C. This was the only generation after
  the physical pass in which old 25°C YES still had a bid: 0.001 with 1,674.52
  visible shares. At 10:25 the bid was already absent.
- A $1 paper entry at average 0.00777461 with the frozen 5% paper fee represents
  122.49887163 shares. Selling all of them at 0.001 would return only
  $0.11637393 net after the exit fee.
- Reinvesting that cash at the simultaneous 26°C ask 0.22 would buy
  0.50378325 shares; using the simultaneous 28°C ask 0.23 would buy
  0.48187963 shares. Even if the selected replacement won, total PnL relative
  to the original $1 would remain about -$0.4962 or -$0.5181.
- At 15:00, when 28°C YES was available at 0.20, old 25°C YES had no bid and
  therefore could not fund a replacement.

Conclusion: the main defect was the premature wrong-degree 25°C entry. A
later replacement could only reduce the already locked loss, not turn this
particular $1 position profitable. Do not label 15:00 as an executable switch;
it was an executable new observation but not an executable exit-and-replace.

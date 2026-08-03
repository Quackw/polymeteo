# Chongqing / ZUCK — 2026-08-03 cold rain lock at 24°C

## Status

- Screenshot time: approximately 17:13 Chongqing local time.
- Screenshot market leader: 24°C at approximately 97%.
- WU current-day summary: running maximum 24°C.
- Official finalized WU daily result: not available at review time.
- Classification is provisional until final settlement is linked.

## Causal aviation weather

Fresh ZUCK METAR observations existed in the NOAA Aviation Weather API but
were absent from the atomic Polymeteo passport.

- 01:00–03:00 local: ZUCK reported 24/24°C with low overcast, mist and showers.
- 08:00 local: 23/23°C, FEW 300 ft, SCT 500 ft, OVC 2,600 ft, visibility
  about 6 km and southerly wind near 6 kt.
- 09:00–17:00: temperature and dew point remained 23/23°C. Light rain showers,
  mist, low SCT layers and OVC near 2,600 ft persisted. Wind was generally
  southerly 6–8 kt.
- 18:00 local: still 23/23°C, OVC, no meaningful reheating.

The saturated boundary layer, persistent low overcast and showers suppressed
solar heating. Exact surface radiation was not archived and is not inferred.
No thunderstorm was reported in the retrieved METAR sequence.

The preliminary ZUCK peak profile has center 15:42 and broad window
14:02–17:22. At 10:00 there was still substantial calendar time to the normal
peak, but the observed cold/rain lock was already persistent.

## Executable market sequence

| Local time | 24 YES bid/ask | 24 NO bid/ask | 25 YES bid/ask | 25 NO bid/ask | 26 YES bid/ask |
|---|---:|---:|---:|---:|---:|
| 08:00 | 0.20 / 0.21 | 0.79 / 0.80 | 0.24 / 0.27 | 0.73 / 0.76 | 0.23 / 0.24 |
| 10:00 | 0.08 / 0.11 | 0.89 / 0.92 | 0.31 / 0.42 | 0.58 / 0.69 | 0.18 / 0.29 |
| 12:00 | 0.24 / 0.28 | 0.72 / 0.76 | 0.40 / 0.55 | 0.45 / 0.60 | 0.18 / 0.25 |
| 14:00 | 0.66 / 0.68 | 0.32 / 0.34 | 0.19 / 0.21 | 0.79 / 0.81 | 0.04 / 0.14 |
| 15:00 | 0.79 / 0.90 | 0.10 / 0.21 | 0.10 / 0.14 | 0.86 / 0.90 | 0.01 / 0.04 |
| 17:00 | 0.97 / 0.98 | 0.02 / 0.03 | 0.02 / 0.03 | 0.97 / 0.98 | 0.001 / 0.003 |

At 10:00, 24°C YES was executable at ask 0.11 with bid 0.08, spread 0.03
and ask depth about $5,663. It later had executable bids of 0.24 at 12:00,
0.66 at 14:00, 0.79 at 15:00 and 0.97 at 17:00. This supports fast exit,
partial exit and hold comparison from one causal entry without implying the
final outcome before official publication.

At the same 10:00 snapshot, 25°C NO was executable at 0.69 and was a broader,
lower-upside alternative to the exclusive 24°C YES bucket.

## System behavior and defect

- The ladder books were captured with real depth.
- WU fast-current ZUCK was stale on a 29 July record.
- Until 15:20 local, the source contract had no current temperature, no
  running maximum and no aviation context (`row_missing`).
- At 15:20 the WU current-day summary supplied running maximum 24°C, but
  current temperature and METAR context remained absent.
- No monetary ZUCK paper position existed for 3 August.
- After the v10 quarantine, the case remained observation-only.
- The late unfitted soft blend still ranked cheap 26°C YES as the best fixed
  dollar shadow observation even though it had no decision influence. This is
  additional evidence for the already quarantined v10 probability defect.
- Orders, Telegram, live and risk were unchanged.

## Classification

- real weather regime: persistent cold/rain lock;
- executable opportunity: 24°C YES, with 25°C NO as a broader alternative;
- missed paper entry: yes;
- source delay/coverage defect: yes;
- station error: no evidence;
- isolated price jump: no;
- late market settlement: no evidence;
- Telegram delay: no;
- official final: pending.

## Permanent lessons

1. Preserve fresh ZUCK METAR context even when WU fast-current is unavailable.
2. Distinguish time remaining to climatological peak from observed persistent
   rain/overcast suppression; store this as evidence, not a blocking filter.
3. Compare current YES, current NO, +1 YES and +2 YES with the same timestamp,
   depth and costs.
4. Do not allow a cheap upper ask and an unfitted probability to outrank the
   physically supported current bucket.
5. Replay the 08:00–15:20 interval causally and link the final WU result later.

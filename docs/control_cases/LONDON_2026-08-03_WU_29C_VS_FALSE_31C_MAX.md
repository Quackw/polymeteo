# London / EGLC — 2026-08-03 WU 29°C versus false 31°C running max

## Status and safety

- Permanent causal replay candidate; official Polymarket settlement pending.
- Settlement station and operational WU station: EGLC.
- Local timezone: Europe/London.
- Observed market leader at review: 29°C YES about 0.9985.
- Paper/shadow only. No live, Telegram, risk or order change.

## Causal WU weather sequence

| Local time | WU temperature | Dew point | Wind | Conditions |
|---|---:|---:|---|---|
| 11:50 | 27°C | 15°C | E 17 km/h | clear/fair |
| 12:50 | 28°C | 14°C | E 20 km/h | clear/fair |
| 13:20 | 29°C | 13°C | E 24 km/h | clear/fair |
| 13:50 | 29°C | 12°C | E 22 km/h | clear/fair |
| 14:50 | 29°C | 12°C | E 24 km/h | clear/fair |
| 15:20 | 29°C | 13°C | E 26 km/h | clear/fair |
| 15:50 | 28°C | 12°C | E 26 km/h | clear/fair |
| 17:20 | 27°C | 12°C | E 28 km/h | clear/fair |

No rain or thunderstorm is present in the retained WU sequence. The case is a
sunny stall/cooling transition under a strengthening easterly flow, not a
convective reversal. Physics snapshots recorded strong shortwave radiation,
so the lack of 30°C must not be attributed to cloud or rain.

## Executable market sequence

| Local time | 29 YES bid/ask | $1 VWAP ask | 30 YES bid/ask |
|---|---:|---:|---:|
| 13:20 | 0.10 / 0.14 | 0.1429 | 0.59 / 0.62 |
| 13:50 | 0.05 / 0.08 | 0.0833 | 0.49 / 0.53 |
| 14:00 | 0.08 / 0.09 | 0.0900 | 0.51 / 0.55 |
| 14:50 | 0.12 / 0.19 | 0.1900 | 0.61 / 0.68 |
| 15:00 | 0.55 / 0.62 | 0.6200 | 0.25 / 0.28 |
| 15:30 | 0.91 / 0.94 | 0.9400 | 0.06 / 0.10 |
| 16:00 | 0.96 / 0.98 | 0.9800 | 0.02 / 0.03 |

The 13:50–14:50 window is economically executable but not risk-free: sunlight
remained strong and 30°C was still physically possible. The replay must score
the duration of the 29°C stall, declining dew point, strengthening easterly
wind, radiation and remaining heating time without using the later outcome.

## System behavior and defects

- The atomic book passport preserved the market ladder but initially marked
  EGLC weather as `row_missing`.
- A separate enriched journal later contained fresh current weather, but its
  running maximum increased to 31°C even though the retained WU settlement
  sequence peaked at 29°C.
- The latest v11 shadow therefore treated 31°C as current and selected NO 32°C
  as a weather-degree observation. It opened no monetary position because the
  NO 32°C ask was unavailable.
- v11 safety stayed paper/shadow-only; orders and Telegram were not sent.
- Legacy flip-paper v2.2 opened 34°C YES before the market date using stale
  weather, then replaced it with 33°C YES. Keep those losses versioned as
  legacy evidence; do not attribute them to v11.

## Required replay assertions

1. WU, METAR, PWS and derived running maxima are independent versioned fields.
2. A running maximum cannot exist without a same-source, same-local-date raw
   observation supporting that value.
3. EGLC market degree selection uses the WU settlement path, while METAR is
   aviation context only when it conflicts with WU.
4. Current YES/NO, +1 YES and +2 YES use the same capture generation and remain
   visible when weather evidence is missing or contradictory.
5. Peak timing is low-confidence until rebuilt from multiple official days;
   the single 16:37 sample cannot silently become a decision boundary.
6. Replay compares entry at 13:50, 14:00, 14:50 and 15:00 using real VWAP,
   exit bid, depth, spread and fees.
7. Market probability near 100% remains provisional until official settlement.
8. No paper/live promotion follows until the WU-versus-31°C provenance defect
   is reproduced and fixed.

# Amsterdam / EHAM — 2026-08-03 WU 31°C versus non-settlement 32°C max

## Status and safety

- Permanent causal replay candidate; official Polymarket settlement pending.
- Settlement station and operational WU station: EHAM (Schiphol).
- Local timezone: Europe/Amsterdam.
- Observed market leader at review: 31°C YES about 0.9995.
- Paper/shadow only. No live, Telegram, risk or order change.

## Causal WU weather sequence

| Local time | WU temperature | Dew point | Wind | Conditions |
|---|---:|---:|---|---|
| 12:25 | 27°C | 14°C | E 11 km/h | clear/fair |
| 13:55 | 29°C | 14°C | ESE 15 km/h | clear/fair |
| 14:25 | 30°C | 14°C | SSE 9 km/h | clear/fair |
| 15:25 | 31°C | 14°C | S 13 km/h | clear/fair |
| 15:55 | 31°C | 14°C | SSW 19 km/h | clear/fair |
| 16:55 | 31°C | 13°C | SW 13 km/h | clear/fair |
| 17:25 | 31°C | 15°C | W 20 km/h | clear/fair |
| 17:55 | 29°C | 15°C | W 22 km/h | clear/fair |

No cloud/rain suppression is present. The market problem is distinguishing a
possible 32°C continuation from a 31°C peak lock after the wind turns and the
late-afternoon radiation declines.

## Executable market sequence

| Local time | 31 YES bid/ask | $1 VWAP ask | 32 YES bid/ask | 32 NO bid/ask |
|---|---:|---:|---:|---:|
| 15:30 | 0.24 / 0.34 | 0.34 | 0.46 / 0.48 | 0.52 / 0.54 |
| 15:50 | 0.20 / 0.28 | 0.28 | 0.63 / 0.69 | 0.31 / 0.37 |
| 16:00 | 0.07 / 0.16 | 0.16 | 0.64 / 0.70 | 0.30 / 0.36 |
| 17:00 | 0.27 / 0.45 | 0.45 | 0.55 / 0.71 | 0.29 / 0.45 |
| 17:10 | 0.62 / 0.66 | 0.66 | 0.27 / 0.36 | 0.64 / 0.73 |
| 17:30 | 0.94 / 0.97 | 0.97 | 0.04 / 0.06 | 0.94 / 0.96 |

The 16:00 entry is economically attractive in hindsight but was still
probabilistic: 32°C remained physically possible under clear skies. A causal
replay must compare exact-31 YES with the more general NO 32°C expression and
must not use the later 17:55 cooling observation early.

## System behavior and defects

- The atomic book passport preserved the ladder while the primary weather row
  was initially missing.
- The enriched/NOAA layer later exposed a 32°C high-water mark, while the WU
  settlement sequence retained for the market peaked at 31°C.
- v11 shadow selected NO 33°C from the non-settlement 32°C high-water mark and
  opened no monetary position because the required ask was unavailable.
- v11 remained observation-only; orders and Telegram were not sent.
- Legacy flip-paper v2.2 made day-before 32→32→33 YES selections using stale
  or date-misaligned weather. Keep those PnLs under the legacy version.

## Required replay assertions

1. WU, METAR and derived maxima retain independent provenance and roles.
2. Non-settlement 32°C cannot move the WU market basket from 31°C to 32°C.
3. Current 31 YES/NO, +1 32 YES and +2 33 YES use one capture generation.
4. The EHAM peak profile remains station-specific and records its sample size.
5. Replay compares 31 YES and NO 32 at 15:30, 15:50, 16:00, 17:00 and 17:10
   with real VWAP, bid exit, depth, spread and fees.
6. An already open 33°C position can be replaced only with a real old bid;
   a missing bid is retained explicitly and never fabricated.
7. Market 99.95% remains provisional until official settlement.

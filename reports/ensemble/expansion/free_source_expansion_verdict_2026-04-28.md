# Free Source Expansion Trading Verdict - 2026-04-28

## Executive Verdict

Meteoblue is the best candidate to integrate first as a **shadow intraday multimodel/risk layer**.

## Recommendation

| Tier | Source | Use |
| --- | --- | --- |
| PRIMARY SHADOW | Meteoblue multimodel-1h | Intraday risk/capped-day/driver layer across trading cities; never settlement truth. |
| BACKUP SHADOW | DWD ICON-EU | Europe deterministic cross-check for London/Paris/Amsterdam. |
| SKIP | MSC GeoMet / SMHI / token-gated GRIB APIs | No direct keyless trading-city edge in this run. |

## USEFUL Rows

| Source | City | Mean 5d | Spread 5d | Delta vs primary | Why |
| --- | --- | ---: | ---: | ---: | --- |
| DWD ICON-EU | EHAM | 20.64 | n/a | 2.81 | Mean diverges from primary by +2.81C. |
| Meteoblue multimodel-1h | EGLC | 18.23 | 1.99 | -0.74 | Independent multimodel spread and non-temperature drivers for intraday correction. |
| Meteoblue multimodel-1h | LFPB | 23.12 | 2.05 | -0.96 | Independent multimodel spread and non-temperature drivers for intraday correction. |
| Meteoblue multimodel-1h | LTFM | 14.16 | 1.33 | 0.31 | Independent multimodel spread and non-temperature drivers for intraday correction. |
| Meteoblue multimodel-1h | LTAC | 16.20 | 1.46 | -1.08 | Independent multimodel spread and non-temperature drivers for intraday correction. |
| Meteoblue multimodel-1h | LLBG | 24.90 | 2.41 | -2.05 | Independent multimodel spread and non-temperature drivers for intraday correction. |
| Meteoblue multimodel-1h | UUWW | 6.98 | 1.71 | -0.45 | Independent multimodel spread and non-temperature drivers for intraday correction. |

## Phase 2

Phase 2 started: `True`.
GRIB/API probes were lightweight only; no full GRIB parse was performed.

## Counts

- USEFUL: `7`
- NEUTRAL: `3`
- NOT WORTH IT: `6`

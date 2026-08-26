# Synoptic Exact WRH Shadow V1 — 2026-08-26

## Verdict

`PARTIAL — US SHADOW RESTORED, INTERNATIONAL COVERAGE UNPROVEN`

Forward boundary:
`SYNOPTIC_EXACT_WRH_SHADOW_V1_20260826T073757Z`.

## Credential proof

- The candidate contained exactly one 32-character Public Token.
- A minimal Server68 request for `KATL`, `air_temp`, UTC timestamps and
  Celsius returned HTTP `200` and Synoptic response `OK`.
- The first probe returned 18 observations; the newest observation was at
  `2026-08-26T07:25:00Z` with `25.0°C`.
- The credential value was never added to Git.  Only its SHA-256 prefix
  `1e6ac351f920` is retained for identity diagnostics.
- The old protected environment was backed up under
  `/opt/weather-hunt/backups/synoptic-exact-wrh-shadow-v1-20260826T073757Z`.
  The active environment is `/etc/weather-hunt/synoptic.env`, mode
  `0600 root:root`.

## Existing runtime

- Git and Server68 SHA-256 are identical for:
  - `work/capture_noaa_wrh_timeseries.py`;
  - `work/capture_us_official_sources.py`.
- `weather-us-official-sources.timer` remains active.
- The first natural service run after credential replacement completed with
  `Result=success`, `ExecMainStatus=0` and no source errors.
- `systemctl --failed` returned zero units.

## Exact local-day check

| Station | Result | Observations | Synoptic precise max | WRH display max | Operational comparison |
|---|---:|---:|---:|---:|---:|
| KATL | OK | 46 | 27.0°C | 27°C | 28.0°C |
| KDAL | OK | 33 | 34.0°C | 34°C | 33.9°C |
| KLGA | OK | 46 | 23.0°C | 23°C | 23.0°C |
| CYYZ | unavailable | 0 | — | — | — |

KATL therefore preserves a real one-degree source divergence for subsequent
forward study; it is not repaired or explained away.  KDAL agrees after WRH
display rounding and KLGA agrees exactly.  CYYZ is rejected by Synoptic with
the upstream category `station unavailable or account access missing`, which
is consistent with international data not being included in the current
trial entitlement.

## Full active-market coverage audit

A single batch request respected account concurrency `1` while checking the
refreshed Aug 27 exact settlement contracts:

- expected NOAA_WRH stations: `48`;
- HTTP/Synoptic result: `200 / OK`;
- returned with `air_temp`: `11`;
- returned empty: `0`;
- absent or outside entitlement: `37`.

Available stations are KATL, KAUS, KBKF, KDAL, KHOU, KLAX, KLGA, KMIA, KORD,
KSEA and KSFO.  They are all US airports.  The missing group contains every
tested non-US station, including CYYZ, EDDM, EFHK, EGLC, EHAM, EPWA, FACT,
LEMD, LFPB, LIMC, LLBG, LTAC, LTFM, MMMX, MPMG, NZWN, OEJN, OPKC, RJTT, RKPK,
RKSI, RPLL, SAEZ, SBGR, UUWW, VILK, WMKK, WSSS, ZBAA, ZGGG, ZGSZ, ZHCC, ZHHH,
ZSPD, ZSQD, ZUCK and ZUUU.

Therefore the current trial credential is proven suitable for the US shadow
subset only.  It cannot support fleet-wide exact WRH observation without an
International Datasets entitlement.

## Safety contract

Synoptic is still an authoritative **shadow** only:

- `shadow_only=true`;
- `decision_influence=false`;
- it cannot change reached, probability, bucket, entry, sizing, owner, TP or
  PnL;
- no historical result is rewritten;
- live trading, orders, risk and Telegram remain off.

Focused source-contract tests: `5 passed`.

## Remaining gates

1. Ask Synoptic whether CYYZ and the other international NOAA/WRH stations
   require the International Datasets option.
2. Keep collecting KATL/KDAL/KLGA forward local-day observations and compare
   them with AviationWeather/NOAA without merging their day maxima.
3. Do not activate Synoptic fleet-wide or as an economic authority until
   provider, station, variable, unit, local date, rounding and international
   coverage are proven.

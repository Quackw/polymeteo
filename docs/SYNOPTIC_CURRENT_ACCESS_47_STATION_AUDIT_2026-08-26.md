# Synoptic Current Access — 47 Station Audit — 2026-08-26

## Verdict

**PROVEN: 47 stations were checked individually and in one batch.**

```yaml
TOTAL: 47
AVAILABLE: 36
MISSING: 11

US:
  total: 11
  available: 0
  missing: 11

International:
  total: 36
  available: 36
  missing: 0

INDIVIDUAL_BATCH_MISMATCHES: 0
```

The requested assertion is exactly true for the current entitlement:

> `47 checked individually + batch → 36/36 International available → 0/11 US available`

There was no international station missing and no US station available.

## Canonical station selection

The list was not assembled manually. It was selected on Server68 from:

- runtime artifact: `/opt/weather-hunt/state/server68/outputs/settlement_source_identity_runtime_v1/latest.json`;
- artifact generated at: `2026-08-26T13:11:23+00:00`;
- event local date: `2026-08-27`;
- exact provider: `NOAA_WRH`;
- required runtime flag: `strategy_runtime_station_configured=true`;
- resulting unique station count: `47`.

The current Aug 27 registry also contains one NOAA/WRH event that is not
configured in the strategy runtime. It was correctly excluded from the
canonical working set instead of silently expanding 47 to 48.

Country is the ISO alpha-2 code derived from the country flag stored in the
same canonical event-contract row. Region is `US` only for `US`; all other
codes are `International`.

## Request contract

- Endpoint: Synoptic Timeseries API.
- Variable: `air_temp`.
- Units: Celsius.
- Observation timezone: UTC.
- Window: most recent 360 minutes.
- Individual requests: 47, sequentially.
- Batch requests: 1.
- Batch result: HTTP `200`, API code
  `1`, message `OK`.
- Batch returned 36 stations.
- Token, Private Key and credentials were not printed, logged, committed or
  stored in this report.

`Individual` is shown as `HTTP/API-code returned-YES/NO`.

## Full 47-station table

| Station | City | Country | Region | Individual | Batch | Obs count | Last obs UTC | Verdict |
|---|---|---|---|---|---|---:|---|---|
| CYYZ | Toronto | CA | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| EDDM | Munich | DE | International | 200/1 YES | YES | 11 | 2026-08-26T13:20:00Z | AVAILABLE |
| EFHK | Helsinki | FI | International | 200/1 YES | YES | 12 | 2026-08-26T13:50:00Z | AVAILABLE |
| EGLC | London | GB | International | 200/1 YES | YES | 11 | 2026-08-26T13:20:00Z | AVAILABLE |
| EHAM | Amsterdam | NL | International | 200/1 YES | YES | 12 | 2026-08-26T13:25:00Z | AVAILABLE |
| EPWA | Warsaw | PL | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| FACT | Cape Town | ZA | International | 200/1 YES | YES | 7 | 2026-08-26T13:00:00Z | AVAILABLE |
| KATL | Atlanta / Hartsfield-Jackson | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KAUS | Austin / Bergstrom | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KBKF | Denver | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KDAL | Dallas / Love Field | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KHOU | Houston / Hobby | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KLAX | Los Angeles / LAX | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KLGA | NYC / LaGuardia | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KMIA | Miami / International | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KORD | Chicago / O'Hare | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KSEA | Seattle / Sea-Tac | US | US | 200/2 NO | NO | 0 | — | MISSING |
| KSFO | San Francisco | US | US | 200/2 NO | NO | 0 | — | MISSING |
| LEMD | Madrid | ES | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| LFPB | Paris | FR | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| LIMC | Milan / Malpensa | IT | International | 200/1 YES | YES | 11 | 2026-08-26T13:20:00Z | AVAILABLE |
| LLBG | Tel Aviv | IL | International | 200/1 YES | YES | 12 | 2026-08-26T13:50:00Z | AVAILABLE |
| LTAC | Ankara | TR | International | 200/1 YES | YES | 11 | 2026-08-26T13:20:00Z | AVAILABLE |
| LTFM | Istanbul | TR | International | 200/1 YES | YES | 11 | 2026-08-26T13:20:00Z | AVAILABLE |
| MMMX | Mexico City | MX | International | 200/1 YES | YES | 5 | 2026-08-26T12:47:00Z | AVAILABLE |
| MPMG | Panama City / Albrook | PA | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| NZWN | Wellington | NZ | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| OEJN | Jeddah | SA | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| OPKC | Karachi | PK | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| RJTT | Tokyo | JP | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| RKPK | Busan | KR | International | 200/1 YES | YES | 7 | 2026-08-26T13:00:00Z | AVAILABLE |
| RKSI | Seoul | KR | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| RPLL | Manila | PH | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| SAEZ | Buenos Aires | AR | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| SBGR | Sao Paulo | BR | International | 200/1 YES | YES | 9 | 2026-08-26T13:35:00Z | AVAILABLE |
| UUWW | Moscow | RU | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| VILK | Lucknow | IN | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| WMKK | Kuala Lumpur | MY | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| WSSS | Singapore | SG | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| ZBAA | Beijing | CN | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| ZGGG | Guangzhou / Baiyun | CN | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| ZGSZ | Shenzhen / Bao'an | CN | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| ZHHH | Wuhan | CN | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| ZSPD | Shanghai | CN | International | 200/1 YES | YES | 12 | 2026-08-26T13:30:00Z | AVAILABLE |
| ZSQD | Qingdao | CN | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| ZUCK | Chongqing | CN | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |
| ZUUU | Chengdu / Shuangliu | CN | International | 200/1 YES | YES | 6 | 2026-08-26T13:00:00Z | AVAILABLE |

## Required controls

- `KATL`: individual `200/2`, returned `NO`, batch `NO`, observations `0`, last `—`, verdict `MISSING`.
- `RKPK`: individual `200/1`, returned `YES`, batch `YES`, observations `7`, last `2026-08-26T13:00:00Z`, verdict `AVAILABLE`.
- `ZBAA`: individual `200/1`, returned `YES`, batch `YES`, observations `12`, last `2026-08-26T13:30:00Z`, verdict `AVAILABLE`.
- `CYYZ`: individual `200/1`, returned `YES`, batch `YES`, observations `6`, last `2026-08-26T13:00:00Z`, verdict `AVAILABLE`.

KATL's sanitized individual API message was: “No stations found for this
request, or your account does not have access to the requested station(s).”
All eleven unavailable US stations returned the same HTTP `200` / API code
`2` category. The API does not distinguish “station absent” from “account
does not have access”; this report does not guess beyond that message.

## Coverage sets

US missing (11/11):

`KATL, KAUS, KBKF, KDAL, KHOU, KLAX, KLGA, KMIA, KORD, KSEA, KSFO`

International available (36/36):

`CYYZ, EDDM, EFHK, EGLC, EHAM, EPWA, FACT, LEMD, LFPB, LIMC, LLBG, LTAC, LTFM, MMMX, MPMG, NZWN, OEJN, OPKC, RJTT, RKPK, RKSI, RPLL, SAEZ, SBGR, UUWW, VILK, WMKK, WSSS, ZBAA, ZGGG, ZGSZ, ZHHH, ZSPD, ZSQD, ZUCK, ZUUU`

## Individual versus batch proof

- Every individually available station also appeared in the batch with
  `air_temp`.
- Every individually unavailable US station was absent from the batch.
- Individual/batch mismatches: `0`.
- Observation counts and latest timestamps matched between the individual and
  batch responses at capture time.

## Safety and scope

This was a read-only coverage audit.

- Synoptic did not change `reached` or source priority.
- Model and Transition V2 were not changed.
- Paper entries created: `0`.
- systemd and credentials were not changed.
- Live trading, real orders, risk and Telegram were not enabled.
- No authoritative activation decision is made by this report.

Audit generated at: `2026-08-26T13:55:54+00:00`.
Schema: `synoptic_current_access_47_station_audit_v1`.

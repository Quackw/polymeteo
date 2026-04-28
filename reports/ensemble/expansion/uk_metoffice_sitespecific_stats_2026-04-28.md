# UK Met Office SiteSpecific London Probe - 2026-04-28

- City: `EGLC` London City Airport shadow forecast
- Coordinates: `51.5050, 0.0553`
- Status: `OK`
- Verdict: `USEFUL_CHECK`
- Temperature values parsed: `338`
- Daily Tmax mean 5d: `19.19` C
- Daily Tmax min/max in response: `16.44 / 23.21` C
- Hourly screen/maxScreenAirTemp max: `17.86 / 17.04` C
- Primary mean/spread from comparison matrix: `18.97 / 1.36` C
- Delta vs primary mean: `0.22` C
- Quota ledger: `data/source_quota_ledger.jsonl`

## Endpoint Checks

| Endpoint | Result | HTTP | Latency ms | Detail |
| --- | --- | ---: | ---: | --- |
| hourly | `OK` | 200 | 315.4 | n/a |
| daily | `OK` | 200 | 267.7 | n/a |

## Recommendation

Use as London/EGLC provider-direct shadow forecast; compare against WU settlement and Open-Meteo before any gate uplift.

## Guardrail

Shadow/report-only source. Do not use as WU settlement truth and do not change London runtime gates from this probe alone.

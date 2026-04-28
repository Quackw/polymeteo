# UK Met Office SiteSpecific London Probe - 2026-04-28

- City: `EGLC` London City Airport shadow forecast
- Coordinates: `51.5050, 0.0553`
- Status: `TOKEN_MISSING`
- Verdict: `TOKEN_MISSING`
- Temperature values parsed: `0`
- Parsed mean/min/max: `n/a / n/a / n/a` C
- Primary mean/spread from comparison matrix: `18.97 / 1.36` C
- Delta vs primary mean: `n/a` C
- Quota ledger: `data/source_quota_ledger.jsonl`

## Endpoint Checks

| Endpoint | Result | HTTP | Latency ms | Detail |
| --- | --- | ---: | ---: | --- |

## Recommendation

Add METOFFICE_SITESPECIFIC_API_KEY to local .env or automation env, then rerun probe.

## Guardrail

Shadow/report-only source. Do not use as WU settlement truth and do not change London runtime gates from this probe alone.

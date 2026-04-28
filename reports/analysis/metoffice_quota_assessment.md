# Met Office Quota Assessment

Generated: 2026-04-28

## Scope

This assessment covers the Met Office Weather DataHub keys added to the Polymeteo configuration surface:

- `METOFFICE_SITESPECIFIC_API_KEY` - SiteSpecific / Global Spot forecast.
- `METOFFICE_ATMOSPHERIC_API_KEY` - Atmospheric models, optional shadow-only future source.
- `METOFFICE_LANDOBS_API_KEY` - Land observations, optional shadow-only future source.

No secret values are stored in this report.

## Official Limits

- SiteSpecific Global Spot free plan: up to 360 calls per day.
- SiteSpecific probabilistic trial: up to 55 calls per day for the first 30 days.
- Land Observations free plan: up to 360 calls per day.
- Atmospheric free plan: 1 GB per month, with request limits governed separately by the atmospheric subscription tier.

Official references:

- Met Office Weather DataHub Site-specific pricing: https://datahub.metoffice.gov.uk/pricing/site-specific
- Met Office Weather DataHub Observations pricing: https://datahub.metoffice.gov.uk/pricing/observations
- Met Office Weather DataHub FAQ: https://datahub.metoffice.gov.uk/support/faqs

Important FAQ note: Site-specific usage visibility is not guaranteed in the dashboard for all site-specific products. HTTP `429` means the daily limit has been reached.

## Current Polymeteo Usage

Current code paths:

- `project_metoffice_london_probe.py` calls two endpoints when manually run:
  - hourly forecast: 1 call
  - daily forecast: 1 call
- `project_system_source_reliability_hardening.py` preflight calls one SiteSpecific endpoint when:
  - `METOFFICE_SITESPECIFIC_API_KEY` is present
  - `SOURCE_PREFLIGHT_LIVE_PROBE` is enabled
  - the hardening module is executed

Met Office is not wired into:

- minute runtime loop
- Telegram card generation
- live truth
- settlement truth
- alerts
- auto-trading

## Budget Scenarios

| Scenario | Calls per run | Runs per day | Total calls/day | Status vs 360/day |
| --- | ---: | ---: | ---: | --- |
| Manual London probe only | 2 | 1 | 2 | SAFE |
| Nightly reliability hardening only | 1 | 1 | 1 | SAFE |
| Probe + nightly hardening | 3 | 1 | 3 | SAFE |
| Hourly hardening heartbeat | 1 | 24 | 24 | SAFE |
| Hourly hardening + hourly probe | 3 | 24 | 72 | SAFE |
| 6 cities, hourly + daily per city once/day | 2 | 6 | 12 | SAFE |
| 6 cities, hourly preflight every hour | 6 | 24 | 144 | SAFE |
| 6 cities, hourly + daily every hour | 12 | 24 | 288 | SAFE but close |
| 13 cities, hourly every hour | 13 | 24 | 312 | SAFE but close |
| 13 cities, hourly + daily every hour | 26 | 24 | 624 | EXCEEDS |

## Verdict

The current London-only shadow integration is safely inside the Met Office SiteSpecific free-plan budget.

Recommended operating rule:

- Use Met Office SiteSpecific for London/EGLC shadow evidence at most once per hour.
- Prefer one endpoint per scheduled reliability run. Use hourly forecast for intraday forecast evidence.
- Run daily endpoint only in nightly evidence jobs or manual diagnostics.
- Do not expand to all 13 cities hourly with both hourly and daily endpoints on the free plan.

## Guardrail Recommendation

Add a local quota guard before wider integration:

- Keep a rolling `data/source_quota_ledger.jsonl`.
- Record `source`, `endpoint`, `city`, `timestamp_utc`, and `status_code`.
- Default soft cap: 300 calls/day for SiteSpecific, leaving a 60-call safety buffer.
- If daily count reaches 300, skip non-critical Met Office probes and mark source as `QUOTA_GUARDED`.

Implementation status:

- `project_source_quota_guard.py` implements the rolling ledger and soft-cap decision.
- `project_metoffice_london_probe.py` uses the guard before SiteSpecific hourly/daily calls.
- `tests/test_source_quota_guard.py` verifies under-cap, soft-cap, unknown-cap, and no-secret ledger behavior.

## Current Risk

Low. The main unresolved item is not quota; it is that the key must be present in the local or automation environment before the probe can verify real API access.

# Free Source Expansion Pack v3

Run date: `2026-04-28`

This is a shadow research pack. It does not alter runtime truth, thresholds, Telegram routing, alerts, or trading logic.

## Verdict Counts

- USEFUL: `7`
- NEUTRAL: `3`
- NOT WORTH IT: `6`
- Phase 2 started: `True`

## Files

- `comparison_matrix_2026-04-28.csv` - source-by-source comparison vs Open-Meteo ECMWF/AIFS and GFS/GEFS-like baseline.
- `free_source_expansion_verdict_2026-04-28.md` - operator verdict and integration priority.
- `uk_metoffice_sitespecific_london_2026-04-28.json` - London/EGLC SiteSpecific shadow probe; key is never written.
- `uk_metoffice_sitespecific_stats_2026-04-28.md` - SiteSpecific access/parser status vs London primary baseline.
- Raw JSON/probe files are retained for reproducibility; API keys are redacted/not written.

## Guardrails

- No source here is settlement truth.
- Any USEFUL source must enter as shadow evidence first.
- DWD/Meteoblue/NOMADS/Met Office can support forecast confidence; METAR/WU settlement remains the truth layer.

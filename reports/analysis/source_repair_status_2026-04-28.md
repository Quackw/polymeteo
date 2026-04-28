# Source Repair Status

Generated: 2026-04-28

## Executive Status

The main source issue was not missing APIs. It was execution context.

When the reliability module ran inside the restricted sandbox, public/token endpoints showed DNS failures. When the same module ran with real network access, the important sources recovered:

- AviationWeather / AVWX fallback: `OK`
- CheckWX fallback: `OK`
- Meteoblue forecast: `OK`
- GribStream AIFS/GFS: `OK`

The remaining token blocker is Met Office SiteSpecific:

- `METOFFICE_SITESPECIFIC_API_KEY`: `TOKEN_MISSING` in local `.env` / process env

No secret values are stored in this report.

## Current Source Matrix

| Source | Current Status | Meaning | Action |
| --- | --- | --- | --- |
| NOAA / METAR primary | OK | Primary live airport observation path is usable. | Keep as runtime primary. |
| AviationWeather / AVWX fallback | OK with real network | Public fallback works; sandbox DNS can create false DOWN. | Treat sandbox DOWN as environment issue; keep operator-visible warning. |
| CheckWX fallback | OK with real network | Token works; endpoint responds. | Keep as runtime fallback after bot reload. |
| WU current / daily history | OK | Settlement-critical source available. | Keep as settlement/reference path. |
| Polymarket Gamma / CLOB | OK | Market evidence files exist and are usable. | Continue unique snapshot counting. |
| Open-Meteo forecast/archive/ensemble | OK | Forecast/model layer is usable. | Keep as primary model layer. |
| NOAA GEFS | PARTIAL | Mean/spread context available; raw members not fully integrated. | Good backup, not primary yet. |
| GribStream AIFS/GFS | OK | Token-backed ensemble source is configured. | Use as shadow ensemble/report layer. |
| ECMWF AWS raw | PARTIAL | Public but high-complexity GRIB path. | Keep as research-only until parser is robust. |
| Meteoblue forecast | OK with real network | Token works and multimodel endpoint responds. | Promote to shadow intraday/risk layer, not truth. |
| Met Office SiteSpecific | TOKEN_MISSING | Code is ready, but local/automation env lacks key. | Add key to `.env` / automation env, then rerun London probe. |
| Local archives / reports / runtime JSON | OK | Local evidence backbone is usable. | Keep protected. |

## What Changed

- Added `project_source_quota_guard.py`.
- Added `data/source_quota_ledger.jsonl` design for source call accounting.
- Wired `project_metoffice_london_probe.py` through the quota guard.
- Soft cap for `metoffice_sitespecific`: 300 calls/day against an official 360 calls/day plan.

## Product Implication

We do not need more APIs right now. The better path is:

1. Keep Open-Meteo + WU + NOAA/METAR as the dependable base.
2. Use Meteoblue + GribStream as shadow model/uncertainty layers.
3. Add Met Office only for London/EGLC after the key is safely present in `.env`.
4. Keep London gated until WU/EGLC reconciliation and market evidence are strong enough.
5. Use quota/failure reports to prevent silent degradation.

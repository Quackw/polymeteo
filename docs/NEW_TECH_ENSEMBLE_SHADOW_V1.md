# NEW_TECH_ENSEMBLE_SHADOW_V1

Status: `ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE`

Unified forward boundary: `2026-08-27T20:15:00Z`

## Purpose

One isolated observation layer compares new ensemble technologies without
changing the Polymeteo strategy:

- direct NOAA HGEFS 62-member ensemble (`31 AIGEFS + 31 GEFS`);
- direct NOAA AIGEFS 31-member ensemble;
- direct NOAA GEFS 31-member physics control;
- ECMWF AIFS ENS v2 51-member AI ensemble;
- ECMWF IFS 51-member physics control.

NOAA fields come directly from NCEP NOMADS `.idx` inventories plus byte ranges
for only the required 2 m TMP records. ECMWF ensemble delivery remains through
Open-Meteo and is labelled `ECMWF/Open-Meteo`. Provider provenance is never
collapsed across those routes.

## Output per station-day

For every model the layer records:

- station, local date, provider, model and technology identity;
- forward `source_first_seen_at_utc` and source payload hash;
- local-day coverage start/end and whether all 24 hours are present;
- member daily maxima, mean, median, spread, p10 and p90;
- empirical exact-degree probabilities;
- a simple Gaussian exact-degree baseline;
- a descriptive `fixed_edge_max_entry_price` baseline.

It also calculates:

- every pairwise mean-Tmax difference;
- `AIGEFS - GEFS`;
- `HGEFS - GEFS`;
- `AIFS ENS v2 - IFS ENS`;
- AI-consensus minus physics-consensus;
- a `WATCH` marker when maximum mean divergence is at least 1.5°C.

These are research measurements, not entry filters.

## Important HGEFS limitation

AIGEFS surface products do not publish daily TMAX. Direct NOAA GEFS and AIGEFS
therefore use the same maximum of 6-hourly instantaneous 2 m TMP samples in the
station-local date. HGEFS is their raw 62-member union. A cycle initialized
after local midnight is `MISSING/PARTIAL_LOCAL_DAY_FORECAST_WINDOW`, never
complete coverage. Probabilities are empirical but uncalibrated and remain
nearest-grid, without station elevation or bias correction.

## Migration boundary

The previous mean-only implementation produced 960 forward cards. They are
preserved byte-for-byte under `migration_diagnostics_v1/evidence_mean_only.jsonl`.
They are not copied into `evidence_unified_v2.jsonl`, do not count toward the
unified evidence target, and cannot be compared as if they had empirical HGEFS
member spread. The canonical owner remains this layer's one state/journal/
health family; the NOAA compute node publishes only a validated staging
generation and never writes canonical evidence.

## Safety boundary

The layer has no writable path to reached, Transition V2, paper positions,
owners, main PnL, live trading, orders, risk or Telegram. It writes only its
own state, append-only evidence journal, latest report and health report.

## Pre-boundary diagnostic canary

At `2026-08-27T19:43:12Z`, a diagnostic run checked RKPK, UUWW, KATL and ZBAA:

- five provider requests succeeded;
- all five models produced cards for all four stations;
- 80 model/day cards and 16 station-day projections were formed, of which 8
  had full 24-hour local-day coverage across all five models;
- trading mutations: `0`.

This canary predates the forward boundary and is not statistical evidence.
For RKPK 2026-08-28 it observed means of 27.6°C HGEFS, 27.074°C AIGEFS,
29.952°C GEFS, 28.208°C AIFS ENS and 27.912°C IFS ENS. The 2.878°C maximum
divergence is exactly the kind of disagreement the layer is intended to retain
for later scoring against official station-day truth.

## Evidence target

Primary unit: independent `station + local_date + forecast snapshot`.

No model-quality conclusion should be made before at least 30 independent
station-days with official truth. A more useful first comparison is 50–100
station-days, reported separately by horizon and complete/partial local-day
coverage.

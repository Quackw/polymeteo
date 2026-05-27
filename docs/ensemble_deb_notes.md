# Ensemble DEB Notes

DEB means Dynamic Error Balancing: models that were more accurate recently for a city/regime receive more weight.

## Current Implementation

Module: `forecast/ensemble_deb_engine.py`

Inputs:

- current forecast values by source, for example `{"GFS": 22.0, "GEFS": 21.2, "ICON-EU": 21.7}`
- optional recent error stats, for example `{"gfs": {"mae_c": 1.2, "sample_size": 12}}`

Steps:

1. Normalize source names.
2. Collapse duplicate families:
   - ICON-D2 / ICON-EU / ICON -> DWD ICON family.
   - HRDPS / RDPS / GDPS / GEM -> ECCC GEM family.
   - GFS / GEFS -> NOAA global family.
   - HRRR / RAP -> NOAA short-range family.
3. Keep the higher-resolution representative when the same family appears twice.
4. Convert recent MAE into inverse-error weights.
5. Use conservative fallback MAE when history is too thin.

Formula:

`raw_weight = 1 / max(mae, min_mae) ** power`

Then weights are normalized to sum to 1.

## Why This Helps

It stops a weak city/model pair from dominating forever. If GFS keeps missing Istanbul by 2-3C but GEFS/ECMWF are closer, GFS weight drops for that context.

## Boundary

DEB is a weather-probability helper. It does not read Polymarket price and does not decide trades.

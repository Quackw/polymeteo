# HGEFS Shadow V1

## Boundary and safety

Unified activation boundary: `NEW_TECH_ENSEMBLE_SHADOW_UNIFIED_V2_20260827T201500Z`.

This is a compute component of the single `NEW_TECH_ENSEMBLE_SHADOW_V1`
owner. It never owns a second evidence journal, health file, or canonical
state.

This layer is forward-only and research-only. It cannot create or modify a
paper entry, owner, position, sizing decision, fee, TP, PnL row, live order,
risk setting or Telegram action. Transition V2 and exact-next code are not
imported. The only join to Transition V2 is a read-only evidence link created
after a card exists.

The causal join accepts only a snapshot whose local capture completed no later
than the card decision clock. A later snapshot is reported as `MISSING` with
`NO_CAUSAL_PRE_CARD_HGEFS_SNAPSHOT`; it is never backfilled as if it had been
available at decision time.

## Data contract

- GEFS: control plus 30 perturbed members (`c00`, `p01..p30`).
- AIGEFS: members `mem000..mem030`.
- HGEFS: the raw union of those 62 members; no duplicated ensemble mean.
- Source: NOAA/NCEP NOMADS HTTPS.
- Grid: 0.25 degree.
- Extraction: verify the regular global 1440x721 grid/scanning contract, then
  address each requested station by its nearest grid index. Any unexpected
  grid contract fails closed as an unsupported field.
- Field: 2 m instantaneous temperature (`TMP`).
- Access: `.idx` inventory plus HTTP byte range for exactly the TMP GRIB
  message. Whole global GRIB files are not downloaded.
- Time: common 00/06/12/18 UTC cycle, common 6-hour forecast leads selected
  only when their valid time falls on a requested station-local market date.

NOAA AIGEFS member surface files do not contain TMAX. V1 therefore uses the
maximum of the four 6-hourly instantaneous 2 m temperature samples in the
station-local day for both systems. This is intentionally labelled
`6h sampled local-day max`: it is not a true daily maximum, is not calibrated,
does not correct grid elevation or station bias, and must not influence any
decision.

If the selected model cycle initialized after a station's local midnight, the
row is retained for retrospective analysis but is marked
`MISSING/PARTIAL_LOCAL_DAY_FORECAST_WINDOW`; partial same-day coverage is never
reported as complete.

## Outputs

Each event row stores the exact station mapping and bucket intervals copied
from the canonical Celsius ladder; per-member sampled maxima; separate GEFS,
AIGEFS and HGEFS bucket frequencies; top-bucket consensus; total-variation,
top-bucket and mean-temperature disagreement; cycle/run/lead clocks; model
freshness; and field-level NOAA URL, byte range, byte count and SHA-256.

Health uses explicit `OK`, `MISSING` and `UNSUPPORTED`. Missing station
identity, incomplete 31+31 members, absent NOAA fields and stale/no common
cycle are never silently filled.

## Runtime topology

Server68 owns the canonical market request and the read-only card link.
Server174 performs forecast compute and publishes an immutable generation with
SHA-256. Server68 validates the manifest, path, size, hash and safety flags
before materializing a generation. No state tree or PnL data is synchronized.

The compute timer runs after expected NOAA cycle completion. CPU, memory and
I/O are constrained, caches are limited to selected TMP records, and the
trading executor is never restarted for installation or canary.
